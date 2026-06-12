#!/usr/bin/env python3
"""
テンバガー候補スクリーニングメインスクリプト
"""
import yaml
import logging
import sys
import re
from pathlib import Path
from datetime import datetime

from fetcher import fetch_screener_candidates, fetch_stock_data, fetch_market_data
from evaluator import evaluate_criteria
from notifier import send_candidates_report, generate_summary_comment
from report import generate_markdown_report

# ログ設定
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(name)s: %(message)s'
)
logger = logging.getLogger('screener')

# 有効な取引所（OTC/ピンクシート除外）
_VALID_EXCHANGES = {'NMS', 'NYQ', 'NGM', 'NCM', 'ASE'}


def load_config():
    config_path = Path(__file__).parent / 'config.yaml'
    with open(config_path, 'r', encoding='utf-8') as f:
        return yaml.safe_load(f)


def main():
    logger.info("=== Tenbagger Screener Started ===")
    config = load_config()

    screening_cfg = config.get('screening', {})
    scoring_cfg = config.get('scoring', {})
    webhook_url = config.get('discord', {}).get('webhook_url', '')

    # 候補銘柄取得
    tickers, band_counts = fetch_screener_candidates(screening_cfg)
    logger.info(f"Evaluating up to {len(tickers)} candidates")

    results = []
    max_eval = min(len(tickers), screening_cfg.get('max_candidates', 80))

    # 漏斗（ファネル）統計の初期化
    funnel_stats = {
        'candidates_fetched': len(tickers),
        'band_counts': band_counts,  # R3-4: バンド別取得内訳
        'fund_excluded': 0,  # R4-2: ファンド/CEF除外
        'lp_excluded': 0,    # R5-1: LP/MLP・投資会社（BDC）除外
        'otc_excluded': 0,
        'mcap_small': 0,
        'mcap_large': 0,
        'growth_low': 0,
        'price_low': 0,
        'ps_high': 0,
        'return_high': 0,
        'fetch_failed': 0,
        'evaluated': 0,
    }

    for i, ticker in enumerate(tickers[:max_eval], 1):
        logger.info(f"[{i}/{max_eval}] Fetching {ticker}...")
        data = fetch_stock_data(ticker)
        if not data:
            funnel_stats['fetch_failed'] += 1
            continue

        # R4-2: ファンド/CEF除外（銘柄名に単語 'Fund' を含む場合はスキップ）
        name = data.get('name', '')
        if name and re.search(r'\bFund\b', name, re.IGNORECASE):
            logger.info(f"{ticker}: Skipped (Fund/CEF: {name})")
            funnel_stats['fund_excluded'] += 1
            continue

        # R5-1: LP/MLP・投資会社（BDC）除外
        # LP/MLP: 分配金重視の器で株価10倍になりにくい
        # 銘柄名が単語として ' LP' で終わる、または ' L.P.' を含む
        if name and (name.endswith(' LP') or ' L.P.' in name):
            logger.info(f"{ticker}: Skipped (LP/MLP: {name})")
            funnel_stats['lp_excluded'] += 1
            continue
        # BDC: 投資会社もテンバガーの趣旨に反する
        # industry が 'Asset Management' かつ 名前に投資会社パターンを含む
        industry = data.get('industry', '')
        if (industry == 'Asset Management'
                and re.search(r'(Investment Corporation|Capital Corporation|Capital Corp)', name)):
            logger.info(f"{ticker}: Skipped (BDC: {name})")
            funnel_stats['lp_excluded'] += 1
            continue

        # OTC/ピンクシート除外（流動性・情報開示の面でテンバガー投資対象外）
        exchange = data.get('exchange', '')
        if exchange and exchange not in _VALID_EXCHANGES:
            logger.info(f"{ticker}: Skipped (OTC/exchange {exchange} excluded)")
            funnel_stats['otc_excluded'] += 1
            continue

        # 事前フィルタ（config準拠）
        mc = data.get('market_cap', 0) or 0
        rg = data.get('revenue_growth', 0) or 0
        price = data.get('price', 0) or 0
        ps = data.get('price_to_sales', 0) or 0
        one_year_ret = data.get('one_year_return')  # Noneの可能性あり
        if mc < screening_cfg.get('min_market_cap', 0):
            logger.info(f"{ticker}: Skipped (market cap too small)")
            funnel_stats['mcap_small'] += 1
            continue
        if mc > screening_cfg.get('max_market_cap', float('inf')):
            logger.info(f"{ticker}: Skipped (market cap too large)")
            funnel_stats['mcap_large'] += 1
            continue
        if rg < screening_cfg.get('min_revenue_growth', 0):
            logger.info(f"{ticker}: Skipped (revenue growth too low)")
            funnel_stats['growth_low'] += 1
            continue
        if price < screening_cfg.get('min_stock_price', 0):
            logger.info(f"{ticker}: Skipped (price too low)")
            funnel_stats['price_low'] += 1
            continue
        # P/S極端に高い銘柄は事前スキップ（夢織り込み済み）
        max_ps = scoring_cfg.get('max_ps_ratio', 15.0)
        if ps > max_ps * 2:
            logger.info(f"{ticker}: Skipped (P/S {ps:.1f} is extremely high)")
            funnel_stats['ps_high'] += 1
            continue
        # 1年リターン50%超は事前スキップ（既に上昇しすぎ）
        # None（データ不足）の場合はフィルタを適用しない（除外しない）
        max_1yr = screening_cfg.get('max_one_year_return', 50.0)
        if one_year_ret is not None and one_year_ret > max_1yr:
            logger.info(f"{ticker}: Skipped (1Y return {one_year_ret:.1f}% is too high)")
            funnel_stats['return_high'] += 1
            continue

        scores = evaluate_criteria(data, scoring_cfg)
        results.append(scores)
        funnel_stats['evaluated'] += 1
        logger.info(f"{ticker}: {scores['judgment']} | {scores['summary']}")

    if not results:
        logger.warning("No valid results generated")
        if webhook_url:
            from notifier import send_discord
            send_discord(
                webhook_url=webhook_url,
                title="⚠️ スクリーニング結果なし",
                description="候補銘柄のデータ取得に失敗しました。Yahoo Finance APIの制限または接続エラーの可能性があります。",
                fields=[],
                color=0xff0000
            )
        return 1

    # テンバガー適合度スコアで降順ソート → 判定順で2次ソート
    order = {'🟢 投資可': 0, '🟡 様子見': 1, '🔴 除外': 2}
    results.sort(key=lambda x: (-x.get('tenbagger_score', 0), order.get(x['judgment'], 99)))

    # 漏斗統計に判定内訳を追加
    green_count = sum(1 for r in results if r['judgment'] == '🟢 投資可')
    yellow_count = sum(1 for r in results if r['judgment'] == '🟡 様子見')
    red_count = sum(1 for r in results if r['judgment'] == '🔴 除外')
    funnel_stats['green'] = green_count
    funnel_stats['yellow'] = yellow_count
    funnel_stats['red'] = red_count

    # 市況データ取得
    logger.info("Fetching market data...")
    market_data = fetch_market_data()
    logger.info(f"Market: S&P500={market_data.get('S&P 500', {}).get('price', 'N/A')}")

    # Discord通知
    if webhook_url:
        send_candidates_report(webhook_url, results, funnel_stats=funnel_stats, market_data=market_data, top_n=3)
    else:
        logger.warning("Discord webhook not configured, skipping notification")

    # ファイル保存
    report_dir = Path(__file__).parent / 'reports'
    report_dir.mkdir(exist_ok=True)
    report_path = report_dir / f"report_{datetime.now().strftime('%Y%m%d_%H%M')}.md"
    with open(report_path, 'w', encoding='utf-8') as f:
        f.write(generate_markdown_report(results, funnel_stats))
    logger.info(f"Report saved to {report_path}")

    # 要約コメントを標準出力に表示
    summary = generate_summary_comment(results, funnel_stats)
    print(summary, flush=True)
    logger.info("Summary printed to stdout")

    logger.info("=== Tenbagger Screener Finished ===")
    return 0


if __name__ == '__main__':
    sys.exit(main())

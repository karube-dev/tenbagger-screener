#!/usr/bin/env python3
"""
テンバガー候補スクリーニングメインスクリプト
"""
import yaml
import logging
import sys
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
    tickers = fetch_screener_candidates(screening_cfg)
    logger.info(f"Evaluating up to {len(tickers)} candidates")

    results = []
    max_eval = min(len(tickers), screening_cfg.get('max_candidates', 80))

    for i, ticker in enumerate(tickers[:max_eval], 1):
        logger.info(f"[{i}/{max_eval}] Fetching {ticker}...")
        data = fetch_stock_data(ticker)
        if not data:
            continue

        # Screener未使用時のフォールバック後処理：configフィルタ適用
        mc = data.get('market_cap', 0) or 0
        rg = data.get('revenue_growth', 0) or 0
        price = data.get('price', 0) or 0
        if mc < screening_cfg.get('min_market_cap', 0):
            logger.info(f"{ticker}: Skipped (market cap too small)")
            continue
        if mc > screening_cfg.get('max_market_cap', float('inf')):
            logger.info(f"{ticker}: Skipped (market cap too large)")
            continue
        if rg < screening_cfg.get('min_revenue_growth', 0):
            logger.info(f"{ticker}: Skipped (revenue growth too low)")
            continue
        if price < screening_cfg.get('min_stock_price', 0):
            logger.info(f"{ticker}: Skipped (price too low)")
            continue

        scores = evaluate_criteria(data, scoring_cfg)
        results.append(scores)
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

    # 判定順にソート
    order = {'🟢 投資可': 0, '🟡 様子見': 1, '🔴 除外': 2}
    results.sort(key=lambda x: order.get(x['judgment'], 99))

    # 市況データ取得
    logger.info("Fetching market data...")
    market_data = fetch_market_data()
    logger.info(f"Market: S&P500={market_data.get('S&P 500', {}).get('price', 'N/A')}")

    # Discord通知
    if webhook_url:
        send_candidates_report(webhook_url, results, market_data=market_data, top_n=3)
    else:
        logger.warning("Discord webhook not configured, skipping notification")

    # ファイル保存
    report_dir = Path(__file__).parent / 'reports'
    report_dir.mkdir(exist_ok=True)
    report_path = report_dir / f"report_{datetime.now().strftime('%Y%m%d_%H%M')}.md"
    with open(report_path, 'w', encoding='utf-8') as f:
        f.write(generate_markdown_report(results))
    logger.info(f"Report saved to {report_path}")

    # 要約コメントを標準出力に表示
    summary = generate_summary_comment(results)
    print(summary, flush=True)
    logger.info("Summary printed to stdout")

    logger.info("=== Tenbagger Screener Finished ===")
    return 0


if __name__ == '__main__':
    sys.exit(main())

import requests
import json
import logging
from typing import List, Dict, Optional
from datetime import datetime

logger = logging.getLogger(__name__)


def generate_summary_comment(results: List[Dict], funnel_stats: Dict = None) -> str:
    """スクリーニング結果の要約コメントを自動生成"""
    green = [r for r in results if r['judgment'] == '🟢 投資可']
    yellow = [r for r in results if r['judgment'] == '🟡 様子見']
    red = [r for r in results if r['judgment'] == '🔴 除外']
    total = len(results)

    lines = []
    lines.append("━━━━ テンバガー候補スクリーニング 要約 ━━━━")
    lines.append(f"実行日時: {datetime.now().strftime('%Y-%m-%d %H:%M')}")
    lines.append(f"評価銘柄数: {total}")
    lines.append(f"")

    # 漏斗統計
    if funnel_stats:
        lines.append("【スクリーニング漏斗】")
        lines.append(f"  取得候補: {funnel_stats.get('candidates_fetched', 0)}")
        skips = []
        if funnel_stats.get('otc_excluded'):
            skips.append(f"OTC除外: {funnel_stats['otc_excluded']}")
        if funnel_stats.get('fund_excluded'):
            skips.append(f"ファンド除外: {funnel_stats['fund_excluded']}")
        if funnel_stats.get('mcap_small'):
            skips.append(f"時価総額小: {funnel_stats['mcap_small']}")
        if funnel_stats.get('mcap_large'):
            skips.append(f"時価総額大: {funnel_stats['mcap_large']}")
        if funnel_stats.get('growth_low'):
            skips.append(f"成長率低: {funnel_stats['growth_low']}")
        if funnel_stats.get('price_low'):
            skips.append(f"株価低: {funnel_stats['price_low']}")
        if funnel_stats.get('ps_high'):
            skips.append(f"P/S高: {funnel_stats['ps_high']}")
        if funnel_stats.get('return_high'):
            skips.append(f"リターン高: {funnel_stats['return_high']}")
        if funnel_stats.get('fetch_failed'):
            skips.append(f"取得失敗: {funnel_stats['fetch_failed']}")
        if skips:
            lines.append(f"  事前除外: {', '.join(skips)}")
        lines.append(f"  評価到達: {funnel_stats.get('evaluated', 0)}")
        lines.append(f"")

    lines.append(f"【結果】")
    lines.append(f"  🟢 投資可: {len(green)}銘柄")
    lines.append(f"  🟡 様子見: {len(yellow)}銘柄")
    lines.append(f"  🔴 除外:   {len(red)}銘柄")
    lines.append("")

    # 🟢銘柄の要約
    if green:
        lines.append("【注目候補 🟢】")
        for r in green:
            name = r.get('name', r['ticker'])
            c = r['c_pass']
            score = r.get('tenbagger_score', 0)
            issues = len(r['flags'])
            lines.append(f"  {r['ticker']} ({name}) — 適合度:{score} C:{c}/7 フラグ:{issues}件")
            if issues > 0:
                lines.append(f"    ⚠️ 要確認: {r['flags'][0]}")

    # 🟡銘柄の要約（最低1件）
    if not green and yellow:
        lines.append("【様子見候補 🟡】")
        for r in yellow[:3]:
            name = r.get('name', r['ticker'])
            score = r.get('tenbagger_score', 0)
            lines.append(f"  {r['ticker']} ({name}) — 適合度:{score} / {r['c_pass']}/7")
    elif not green and not yellow and red:
        # 🟢も🟡もゼロの場合、適合度上位3銘柄を表示
        lines.append("【全滅だが上位候補（参考）】")
        top3 = sorted(results, key=lambda x: -x.get('tenbagger_score', 0))[:3]
        for r in top3:
            name = r.get('name', r['ticker'])
            score = r.get('tenbagger_score', 0)
            # 主なFAIL理由を2つ抽出
            fail_reasons = []
            for k, v in r['details'].items():
                if v.startswith('FAIL'):
                    reason_short = v.split('(')[0].strip().replace('FAIL ', '')
                    fail_reasons.append(reason_short)
            fail_str = ', '.join(fail_reasons[:2]) if fail_reasons else '定量評価問題なし'
            lines.append(f"  {r['ticker']} ({name}) — 適合度:{score} FAIL: {fail_str}")

    # 🔴除外の主な理由
    if red:
        lines.append("")
        lines.append("【除外銘柄の主な理由 🔴】")
        fail_reasons = {}
        for r in red:
            for k, v in r['details'].items():
                if v.startswith('FAIL'):
                    reason_short = v.split('(')[0].strip().replace('FAIL ', '')
                    fail_reasons[reason_short] = fail_reasons.get(reason_short, 0) + 1
        top_reasons = sorted(fail_reasons.items(), key=lambda x: -x[1])[:5]
        for reason, count in top_reasons:
            lines.append(f"  • {reason}: {count}銘柄")

    # 次のアクション
    lines.append("")
    lines.append("【次のアクション】")
    if green:
        lines.append(f"  1. 🟢 {green[0]['ticker']} の定性項目を手動調査（モート・経営陣・製品依存）")
        lines.append(f"  2. 次期決算日を確認し、エントリータイミングを検討")
    elif yellow:
        lines.append(f"  1. 🟡銘柄の中で改善の兆しがあるものを追跡")
        lines.append(f"  2. 新興セクター（量子・宇宙・AIヘルスケア）の動向を注視")
    else:
        lines.append(f"  1. 適合度上位銘柄の定性項目を手動調査")
        lines.append(f"  2. スクリーニング条件の緩和または銘柄リストの拡充を検討")
    lines.append(f"  3. 次回実行: 明日 12:00 (cron)")
    lines.append("")
    lines.append("━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━")

    return '\n'.join(lines)


def _build_short_comment(green: List[Dict], yellow: List[Dict], red: List[Dict]) -> str:
    """Discord通知用の短い要約コメント"""
    parts = []
    if green:
        names = ', '.join([f"{r['ticker']}({r.get('tenbagger_score',0)})" for r in green[:3]])
        parts.append(f"🟢 注目: {names}")
    if not green and yellow:
        best = yellow[0]
        parts.append(f"🟡 最有望: {best['ticker']} 適合度{best.get('tenbagger_score',0)} ({best['c_pass']}/7)")
    if red:
        # 除外の最多理由を1つ
        fail_reasons = {}
        for r in red:
            for k, v in r['details'].items():
                if v.startswith('FAIL'):
                    reason_short = v.split('(')[0].strip().replace('FAIL ', '')
                    fail_reasons[reason_short] = fail_reasons.get(reason_short, 0) + 1
        if fail_reasons:
            top = max(fail_reasons.items(), key=lambda x: x[1])
            parts.append(f"最多除外理由: {top[0]} ({top[1]}件)")

    if not parts:
        parts.append("要手動確認: 全銘柄に定性フラグあり")
    return ' / '.join(parts)


def _build_market_lines(market_data: Optional[Dict]) -> str:
    """市況データを見やすいテキストに整形"""
    if not market_data:
        return "（市況データ取得できず）"

    lines = []
    for name in ['S&P 500', 'NASDAQ', 'VIX', '10Y Treasury']:
        d = market_data.get(name)
        if d is None:
            lines.append(f"**{name}**: N/A")
            continue
        sign = '+' if d['change'] >= 0 else ''
        if name == '10Y Treasury':
            lines.append(f"**{name}**: {d['price']:.2f}% ({sign}{d['change_pct']:.2f}bp)")
        elif name == 'VIX':
            vix_level = "😨高" if d['price'] > 25 else ("😐中" if d['price'] > 18 else "🙂低")
            lines.append(f"**{name}**: {d['price']:.2f} {vix_level} ({sign}{d['change_pct']:.1f}%)")
        else:
            lines.append(f"**{name}**: {d['price']:,.0f} ({sign}{d['change']:+,.0f} / {sign}{d['change_pct']:.2f}%)")
    return '\n'.join(lines)


def send_discord(webhook_url: str, title: str, description: str, fields: List[Dict], color: int = 0x00ff00):
    """DiscordにEmbedを送信"""
    if not webhook_url:
        logger.warning("No webhook URL configured")
        return False

    embed = {
        "title": title,
        "description": description[:4096],
        "color": color,
        "fields": [],
        "footer": {"text": "Tenbagger Screener | 投資は自己責任"}
    }

    for f in fields:
        embed["fields"].append({
            "name": str(f.get('name', ''))[:256],
            "value": str(f.get('value', ''))[:1024],
            "inline": bool(f.get('inline', False))
        })

    payload = {"embeds": [embed]}

    try:
        resp = requests.post(webhook_url, json=payload, timeout=30)
        resp.raise_for_status()
        logger.info("Discord notification sent successfully")
        return True
    except Exception as e:
        logger.error(f"Failed to send Discord notification: {e}")
        return False


def send_candidates_report(webhook_url: str, results: List[Dict], funnel_stats: Dict = None, market_data: Dict = None, top_n: int = 3):
    """候補銘柄のレポートをDiscordに送信（上位3銘柄のみ + 市況）"""
    green = [r for r in results if r['judgment'] == '🟢 投資可']
    yellow = [r for r in results if r['judgment'] == '🟡 様子見']
    red = [r for r in results if r['judgment'] == '🔴 除外']

    # 市況行を生成
    market_lines = _build_market_lines(market_data)

    # 漏斗サマリー
    funnel_summary = ""
    if funnel_stats:
        funnel_summary = (
            f"\n**📊 スクリーニング漏斗**\n"
            f"取得: {funnel_stats.get('candidates_fetched', 0)} → "
            f"評価: {funnel_stats.get('evaluated', 0)} → "
            f"🟢{funnel_stats.get('green', 0)} 🟡{funnel_stats.get('yellow', 0)} 🔴{funnel_stats.get('red', 0)}\n"
        )

    description = (
        f"**スクリーニング結果概要**\n"
        f"🟢 投資可: {len(green)}銘柄 | 🟡 様子見: {len(yellow)} | 🔴 除外: {len(red)}"
        f"{funnel_summary}\n"
        f"**📈 本日の市況**\n{market_lines}\n\n"
        f"**📝 要約**\n"
        f"{_build_short_comment(green, yellow, red)}\n\n"
        f"※定量データに基づく自動判定です。定性項目は要手動確認。"
    )

    fields = []

    # 🟢上位3銘柄のみ表示
    for r in green[:3]:
        detail_lines = '\n'.join([f"- {k}: {v}" for k, v in r['details'].items()])
        score = r.get('tenbagger_score', 0)
        val = f"**適合度:** {score}/100\n**スコア:** {r['summary']}\n**詳細:**\n{detail_lines}\n"
        if r['flags']:
            flag_lines = '\n'.join([f"• {f}" for f in r['flags'][:5]])
            val += f"**要確認項目:**\n{flag_lines}\n"
        fields.append({
            "name": f"{r['judgment']} {r['ticker']} ({r['name']})",
            "value": val,
            "inline": False
        })

    if not green and yellow:
        # 🟢ゼロなら🟡トップ1を表示
        r = yellow[0]
        fields.append({
            "name": f"{r['judgment']} {r['ticker']} ({r['name']})",
            "value": f"{r['summary']}\n要確認: {', '.join(r['flags'][:3])}" if r['flags'] else r['summary'],
            "inline": False
        })

    if not green and not yellow and red:
        # 🟢も🟡もゼロなら適合度上位3銘柄を表示
        top3 = sorted(results, key=lambda x: -x.get('tenbagger_score', 0))[:3]
        for r in top3:
            # 主なFAIL理由を2つ抽出
            fail_reasons = []
            for k, v in r['details'].items():
                if v.startswith('FAIL'):
                    reason_short = v.split('(')[0].strip().replace('FAIL ', '')
                    fail_reasons.append(reason_short)
            fail_str = ', '.join(fail_reasons[:2]) if fail_reasons else '定量評価問題なし'
            score = r.get('tenbagger_score', 0)
            fields.append({
                "name": f"🔴 参考 {r['ticker']} ({r['name']})",
                "value": f"**適合度:** {score}/100\n**主なFAIL理由:** {fail_str}\n**スコア:** {r['summary']}",
                "inline": False
            })

    send_discord(
        webhook_url=webhook_url,
        title="📊 テンバガー候補スクリーニングレポート",
        description=description,
        fields=fields,
        color=0x3498db
    )

    # 🟢銘柄があれば個別に投資戦略を送信（簡易版）
    for r in green[:3]:
        strategy_fields = [
            {"name": "最大カタリスト", "value": "次期決算の売上加速・黒字化発表（要手動調査）", "inline": False},
            {"name": "エントリー戦略", "value": f"現在株価 ${r.get('price', 0):.2f} 付近。52週安値からの割安性を確認", "inline": False},
            {"name": "イグジット戦略", "value": "テンバガー到達で25%利確、残りは追跡。損切りは-30%またはR条件3つ以上FAILで", "inline": False},
            {"name": "ポジションサイズ", "value": "ポートフォリオの3〜5%まで（テンバガー枠内で最大20%）", "inline": False},
            {"name": "監視KPI", "value": "四半期売上成長率維持、FCF改善、発行株数変動、insider取引", "inline": False},
        ]
        send_discord(
            webhook_url=webhook_url,
            title=f"🎯 {r['ticker']} 投資戦略（簡易）",
            description=f"{r['name']} | {r['summary']}",
            fields=strategy_fields,
            color=0x2ecc71
        )

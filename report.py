from typing import List, Dict, Optional
from datetime import datetime


def generate_markdown_report(results: List[Dict], funnel_stats: Optional[Dict] = None) -> str:
    """マークダウンレポートを生成（ファイル保存用）"""
    lines = [
        "# テンバガー候補スクリーニングレポート",
        f"生成日時: {datetime.now().strftime('%Y-%m-%d %H:%M')}",
        "",
    ]

    # 漏斗セクション
    if funnel_stats:
        lines.extend([
            "## スクリーニング漏斗",
            "",
            f"| 段階 | 件数 |",
            f"|------|------|",
            f"| 取得候補数 | {funnel_stats.get('candidates_fetched', 0)} |",
        ])
        # R3-4: バンド別取得内訳
        band_counts = funnel_stats.get('band_counts', {})
        if band_counts and any(k.startswith('band') for k in band_counts):
            band_labels = {'bandA': 'バンドA(C1理想 $200M〜$1B)', 'bandB': 'バンドB(中型 $1B〜$2.5B)', 'bandC': 'バンドC(大型 $2.5B〜$5B)'}
            for band_key in ['bandA', 'bandB', 'bandC']:
                if band_key in band_counts:
                    label = band_labels.get(band_key, band_key)
                    lines.append(f"| ├ 取得内訳 {label} | {band_counts[band_key]} |")
        lines.extend([
            f"| ├ 時価総額小さすぎ除外 | {funnel_stats.get('mcap_small', 0)} |",
            f"| ├ 時価総額大きすぎ除外 | {funnel_stats.get('mcap_large', 0)} |",
            f"| ├ OTC/取引所対象外除外 | {funnel_stats.get('otc_excluded', 0)} |",
            f"| ├ ファンド/CEF除外 | {funnel_stats.get('fund_excluded', 0)} |",
            f"| ├ LP/投資会社除外 | {funnel_stats.get('lp_excluded', 0)} |",
            f"| ├ 売上成長率低除外 | {funnel_stats.get('growth_low', 0)} |",
            f"| ├ 株価低除外 | {funnel_stats.get('price_low', 0)} |",
            f"| ├ P/S高除外 | {funnel_stats.get('ps_high', 0)} |",
            f"| ├ 1年リターン高除外 | {funnel_stats.get('return_high', 0)} |",
            f"| ├ データ取得失敗 | {funnel_stats.get('fetch_failed', 0)} |",
            f"| ├→ 評価到達 | {funnel_stats.get('evaluated', 0)} |",
            f"| │  ├ 🟢 投資可 | {funnel_stats.get('green', 0)} |",
            f"| │  ├ 🟡 様子見 | {funnel_stats.get('yellow', 0)} |",
            f"| │  └ 🔴 除外 | {funnel_stats.get('red', 0)} |",
            "",
        ])

    lines.extend([
        "## 判定基準（実用レベル版）",
        "- 🟢 投資可: C>=6/7 かつ R=0/7 かつ 核心RF全PASS かつ 希薄化合格",
        "- 🟡 様子見: C>=4/7 かつ R<=2/7 かつ 核心RF<=1FAIL かつ 希薄化<=1FAIL",
        "- 🔴 除外: 上記以外",
        "",
        "* = yfinance欠損のため自前計算値",
        "",
        "## 総合判定マトリクス",
        "",
        "| 銘柄 | 名称 | 適合度 | 株価 | 時価総額($B) | セクター | P/S | 売上成長率(%) | C条件 | R条件 | 核心RF | 希薄化 | 総合判定 |",
        "|------|------|--------|------|-------------|---------|-----|-------------|-------|-------|--------|--------|---------|",
    ])

    for r in results:
        rf = 'PASS' if len(r['rf_fail']) == 0 else f"FAIL({len(r['rf_fail'])})"
        dil = 'PASS' if len([x for x in r['d_fail'] if 'データ不足' not in x and '要手動' not in x]) == 0 else 'FAIL'
        score = r.get('tenbagger_score', 0)
        price = r.get('price', 0) or 0
        mc_b = (r.get('market_cap', 0) or 0) / 1e9
        sector = r.get('sector', 'N/A')
        ps = r.get('price_to_sales', 0) or 0
        if r.get('currency_mismatch'):
            ps_display = "N/A"
        else:
            ps_display = f"{ps:.1f}"
            if r.get('ps_is_calculated'):
                ps_display += "*"
        rg = (r.get('revenue_growth', 0) or 0) * 100
        lines.append(
            f"| {r['ticker']} | {r['name']} | {score} | ${price:.2f} | {mc_b:.2f} | {sector} | {ps_display} | {rg:.1f} | {r['c_pass']}/7 | {r['r_fail']}/7 | {rf} | {dil} | {r['judgment']} |"
        )

    lines.extend([
        "",
        "## 詳細評価",
        "",
    ])

    # 判定に関係なく適合度上位5銘柄を詳細表示（🔴の場合は見出しに「（参考）」を付ける）
    top5 = sorted(results, key=lambda x: -x.get('tenbagger_score', 0))[:5]
    for r in top5:
        label = r['judgment']
        if r['judgment'] == '🔴 除外':
            label = '🔴 除外（参考）'
        lines.extend([
            f"### {r['ticker']} - {r['name']} ({label})",
            f"- スコアサマリー: {r['summary']}",
            "",
            "#### 肯定条件 (C1-C7)",
        ])
        for k, v in r['details'].items():
            if k.startswith('C'):
                lines.append(f"- {k}: {v}")
        lines.extend([
            "",
            "#### 否定条件 (R1-R7)",
        ])
        for k, v in r['details'].items():
            if k.startswith('R'):
                lines.append(f"- {k}: {v}")
        if r['flags']:
            lines.extend([
                "",
                "#### ⚠️ 要手動確認項目",
            ])
            for f in r['flags']:
                lines.append(f"- {f}")
        lines.append("")

    return '\n'.join(lines)

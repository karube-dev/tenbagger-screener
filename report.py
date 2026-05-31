from typing import List, Dict
from datetime import datetime

def generate_markdown_report(results: List[Dict]) -> str:
    """マークダウンレポートを生成（ファイル保存用）"""
    lines = [
        "# テンバガー候補スクリーニングレポート",
        f"生成日時: {datetime.now().strftime('%Y-%m-%d %H:%M')}",
        "",
        "## 判定基準",
        "- 🟢 投資可: C>=4/7 かつ R<=2/7 かつ 核心RF全PASS かつ 希薄化合格",
        "- 🟡 様子見: C>=4/7 だが R 2-3/7 または 核心RF 1つFAIL",
        "- 🔴 除外: R>=3/7 または 核心RF >=2つFAIL または 希薄化不合格",
        "",
        "## 総合判定マトリクス",
        "",
        "| 銘柄 | 名称 | C条件 | R条件 | 核心RF | 希薄化 | 総合判定 |",
        "|------|------|-------|-------|--------|--------|---------|",
    ]

    for r in results:
        rf = 'PASS' if len(r['rf_fail']) == 0 else f"FAIL({len(r['rf_fail'])})"
        dil = 'PASS' if len([x for x in r['d_fail'] if 'データ不足' not in x and '要手動' not in x]) == 0 else 'FAIL'
        lines.append(
            f"| {r['ticker']} | {r['name']} | {r['c_pass']}/7 | {r['r_fail']}/7 | {rf} | {dil} | {r['judgment']} |"
        )

    lines.extend([
        "",
        "## 詳細評価",
        "",
    ])

    for r in results:
        if r['judgment'] == '🔴 除外':
            continue
        lines.extend([
            f"### {r['ticker']} - {r['name']} ({r['judgment']})",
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

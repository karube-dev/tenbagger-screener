#!/usr/bin/env python3
"""
opencode CLIを呼び出し、テンバガーレポートを専門家目線で分析しDiscordへ送信
"""
from __future__ import annotations
import subprocess
import json
import sys
import yaml
import re
import logging
from pathlib import Path

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(name)s: %(message)s'
)
logger = logging.getLogger('analyze')

PROMPT = """あなたは10年の実績を持つプロの株式アナリストです。
以下のテンバガー候補スクリーニングレポートを読んで、
専門家目線の考察を**日本語**で簡潔に作成してください。

必ず以下の構成で出力してください：

### 1. 最注目銘柄（🟢の中で最もテンバガー可能性が高い銘柄）
- 銘柄名とその理由（3〜4行）

### 2. 各🟢銘柄の分析
- 決定的な強み
- 隠れたリスク（定性フラグを含む）
- 判定への信頼度（★★★〜★☆☆）

### 3. 要注意銘柄（🟡の中で偽テンバガーの危険があるもの）
- どの銘柄がどのレッドフラグに引っかかっているか

### 4. マクロ環境を踏まえた所感
- 現在の金利・市場環境で小型成長株に追い風か逆風か

### 5. ポートフォリオ構成提案
- 複数銘柄への分散比率

### 6. 今後のチェックポイント
- 次回実行までに確認すべきこと

「要手動確認」フラグについては、定量データから推測できる範囲でリスク評価してください。
投資判断の最終責任は投資家自身にあることを明記してください。

---

## レポート
"""


def load_config():
    config_path = Path(__file__).parent / 'config.yaml'
    with open(config_path, 'r', encoding='utf-8') as f:
        return yaml.safe_load(f)


def find_latest_report() -> Path | None:
    report_dir = Path(__file__).parent / 'reports'
    if not report_dir.exists():
        return None
    reports = sorted(report_dir.glob('report_*.md'), reverse=True)
    return reports[0] if reports else None


def strip_ansi(text: str) -> str:
    ansi_escape = re.compile(r'\x1B(?:[@-Z\\-_]|\[[0-?]*[ -/]*[@-~])')
    return ansi_escape.sub('', text)


def run_opencode_analysis(report_path: Path, model: str = "deepseek-v4-flash") -> str:
    """opencode CLIを呼び出して専門家コメントを生成"""
    with open(report_path, 'r', encoding='utf-8') as f:
        report_content = f.read()

    # レポートが長すぎる場合は🔴除外銘柄を省略
    report_lines = report_content.split('\n')
    trimmed_lines = []
    skip_red = False
    for line in report_lines:
        if line.startswith('### ') and '🔴' not in line:
            skip_red = False
        if '🔴 除外' in line and line.startswith('### '):
            skip_red = True
        if not skip_red:
            trimmed_lines.append(line)
    trimmed_report = '\n'.join(trimmed_lines)

    full_input = PROMPT + trimmed_report

    cmd = [
        "opencode", "run",
        "--dangerously-skip-permissions",
        "--model", model,
        "--format", "json",
    ]

    logger.info(f"Running opencode run with model={model}...")
    try:
        result = subprocess.run(
            cmd,
            input=full_input,
            capture_output=True,
            text=True,
            timeout=300,  # 5分
        )

        if result.returncode != 0:
            stderr = result.stderr[:500]
            logger.error(f"opencode failed: {stderr}")
            return f"opencodeエラー (exit={result.returncode}): {stderr}"

        # JSON Linesからテキストを抽出
        comment_parts = []
        for line in result.stdout.strip().split('\n'):
            line = line.strip()
            if not line or not line.startswith('{'):
                continue
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                continue

            evt_type = event.get('type', '')

            # Try to extract text from 'part.text' (opencode JSON format)
            part = event.get('part')
            part_text = ''
            if isinstance(part, dict):
                if 'text' in part and isinstance(part['text'], str):
                    part_text = part['text']
                elif 'message' in part and isinstance(part['message'], dict):
                    part_text = part['message'].get('content', '')

            # Fallback: direct event.text or event.message.content
            direct_text = event.get('text', '')
            if not direct_text and 'message' in event and isinstance(event['message'], dict):
                direct_text = event['message'].get('content', '')

            text = part_text or direct_text
            if text and isinstance(text, str) and len(text) > 50:
                comment_parts.append(text)

        if comment_parts:
            # 最後の（最も長い）テキストが最終回答であることが多い
            comment_parts.sort(key=len, reverse=True)
            return comment_parts[0]

        # フォールバック: stderrに有用な出力があるか
        if result.stderr.strip():
            return strip_ansi(result.stderr.strip())

        return "（分析結果を抽出できませんでした。opencodeの出力形式が変わった可能性があります。）"

    except subprocess.TimeoutExpired:
        return "⏰ 分析がタイムアウトしました（5分）。レポートが長すぎる可能性があります。"
    except FileNotFoundError:
        return "❌ opencodeコマンドが見つかりません。パスを確認してください。"
    except Exception as e:
        return f"分析エラー: {e}"


def main():
    config = load_config()
    webhook_url = config.get('discord', {}).get('webhook_url', '')
    model = config.get('opencode', {}).get('model', 'deepseek-v4-flash')

    report_path = find_latest_report()
    if not report_path:
        logger.error("No report found in reports/")
        return 1

    logger.info(f"Analyzing: {report_path.name}")
    commentary = run_opencode_analysis(report_path, model=model)

    # 結果を表示
    print("=" * 60)
    print("        専門家分析コメント")
    print("=" * 60)
    print(commentary)
    print("=" * 60)

    # Discordに送信
    if webhook_url and commentary:
        from notifier import send_discord

        # 長すぎる場合は分割
        if len(commentary) > 3800:
            # 最初のチャンクを送信
            chunks = [commentary[i:i+3800] for i in range(0, len(commentary), 3800)]
            for idx, chunk in enumerate(chunks[:3]):  # 最大3チャンク
                title = f"🧠 専門家分析コメント" if idx == 0 else f"🧠 専門家分析コメント（続き {idx+1}）"
                send_discord(
                    webhook_url=webhook_url,
                    title=title,
                    description=chunk,
                    fields=[],
                    color=0xe67e22
                )
        else:
            send_discord(
                webhook_url=webhook_url,
                title="🧠 専門家分析コメント",
                description=commentary,
                fields=[],
                color=0xe67e22
            )
        logger.info("Expert commentary sent to Discord")

    return 0


if __name__ == '__main__':
    sys.exit(main())

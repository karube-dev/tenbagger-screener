#!/bin/bash
# テンバガースクリーニング デイリー実行スクリプト
# crontab: 0 3 * * * /home/userland/tenbagger-screener/run_daily.sh
# (UTC 3:00 = JST 12:00)

set -e
cd /home/userland/tenbagger-screener

# cron実行時はPATHが狭いので追加
export PATH="$PATH:/home/userland/.opencode/bin:/usr/local/bin:$HOME/.local/bin"

LOG_FILE="screener.log"
TIMESTAMP=$(date '+%Y-%m-%d %H:%M:%S')

{
    echo "========================================"
    echo " Tenbagger Daily Run: $TIMESTAMP"
    echo "========================================"

    # Step 1: スクリーニング実行（データ取得・定量評価）
    echo "[1/3] Running screener..."
    /usr/bin/python3 screener.py
    echo "[1/3] Done."

    # Step 2: LLM専門家分析
    echo "[2/3] Running expert analysis via opencode..."
    /usr/bin/python3 analyze.py
    echo "[2/3] Done."

    # Step 3: 完了
    echo "[3/3] All tasks completed."
    echo "========================================"

} >> "$LOG_FILE" 2>&1

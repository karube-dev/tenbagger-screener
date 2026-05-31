#!/bin/bash
# RKLB週次レポート ラッパー
# crontab: 0 20 * * 5 /home/userland/tenbagger-screener/run_rklb.sh
# (UTC 20:00 = 金曜 US市場クローズ後 = JST 土曜 5:00)

set -e
cd /home/userland/tenbagger-screener

# cron用のPATH設定
export PATH="$PATH:/home/userland/.opencode/bin:/usr/local/bin:$HOME/.local/bin"

/usr/bin/python3 rklb_report.py >> screener.log 2>&1

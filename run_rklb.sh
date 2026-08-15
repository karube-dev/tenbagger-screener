#!/bin/bash
# RKLB週次レポート ラッパー
# crontab: 0 20 * * 5 /Users/karubemegumisei/tenbagger-screener/run_rklb.sh
# (UTC 20:00 = 金曜 US市場クローズ後 = JST 土曜 5:00)

set -e
cd /Users/karubemegumisei/tenbagger-screener

# cron用のPATH設定
export PATH="$PATH:/usr/local/bin:$HOME/.local/bin:$HOME/Library/Python/3.*/bin"

/opt/homebrew/bin/python3 rklb_report.py >> screener.log 2>&1

# Tenbagger Screener

テンバガー（10倍株）候補を3段階フレームワークで自動スクリーニングし、Discordへレポート通知するシステム。

## セットアップ

```bash
cd /home/userland/tenbagger-screener
pip install -r requirements.txt
```

## 実行

```bash
python screener.py
```

## cron設定（毎週金曜 12:00 JST）

システムタイムゾーンは UTC のため、cron 時刻は UTC で指定する。

```bash
crontab -e
```

以下を追加:

```
0 3 * * 5 /home/userland/tenbagger-screener/run_daily.sh   # UTC 3:00 = JST 12:00（金曜）
```

## 判定フロー

1. **事前フィルタ**: 時価総額$300M〜$20B、売上成長率20%以上
2. **肯定評価 (C1-C7)**: 時価総額・成長率・収益性等を定量評価
3. **否定フィルタ (R1-R7 + RF1-3 + D1-3)**: 偽テンバガーレッドフラッグを検出
4. **総合判定**: 🟢投資可 / 🟡様子見 / 🔴除外

## 注意

- 定性項目（モートの実在性、一製品依存、CEOの適性等）は自動判定困難のため「要手動確認」としてフラグを立てています
- 🟢銘柄も必ず目視で確認してください
- 投資は自己責任で行ってください
- `config.yaml` に Discord Webhook URL が含まれています。git等で公開リポジトリにpushしないよう注意してください
- Yahoo Finance Screenerが利用できない環境では、内蔵のフォールバックリスト（代表的小型成長株）を使用します。全上場銘柄の網羅的スキャンが必要な場合は別途全ティッカーリストのインポート機能を追加してください

# 改善実装指示書 ラウンド6追補（通貨不整合の検出）

R6-1/R6-2（P/S・EV/Rフォールバック計算と`*`表示）は実装済み・検証済み。
その検証中に、より深刻な問題が**実データで確認された**。再調査不要、実装に集中すること。

確認済みの事実:
- 適合度1位 CEPU: marketCap は USD ($2.38B) だが totalRevenue は**アルゼンチンペソ建て**
  （1.23兆ARS）。yfinance の P/S=0.0019 は通貨混在の無意味な値。
  さらに「売上成長率63.1%」は**ペソ建て名目値**であり、アルゼンチンの高インフレ下では
  実質成長を全く反映しない。トップ銘柄がインフレで歪んだデータで選ばれていた
- 🟢3位 VINP も financialCurrency='BRL'（ブラジルレアル建て財務）で P/S 0.6 は信頼不能
- 検出方法: `info.get('financialCurrency')` と `info.get('currency')` の不一致で判定できる
  （実測: CEPU → currency='USD', financialCurrency='ARS' / DLO・CXT → 両方'USD'）
- R6-1のフォールバック計算（market_cap/total_revenue）も通貨不整合時は混在計算になるため
  **発動させてはいけない**

---

## R6-3: fetcher.py — 通貨情報の取得と不整合検出

`fetch_stock_data()` で:
- data dict に `currency: info.get('currency', '')` と
  `financial_currency: info.get('financialCurrency', '')` を追加
- 両方が非空で不一致の場合 `currency_mismatch: True` を data dict に追加
- **通貨不整合時は R6-1 のフォールバック計算をスキップ**し、さらに yfinance 由来の
  `price_to_sales` / `ev_to_revenue` も信頼不能なので **0 にリセット**する
  （0 なら evaluator の既存ロジックが「P/Sデータ欠落 -10点」を自然に適用する）

## R6-4: evaluator.py — 通貨不整合ペナルティと高インフレ通貨のC2無効化

- モジュール定数 `_HIGH_INFLATION_CURRENCIES = ['ARS', 'TRY', 'VES', 'EGP', 'NGN', 'LBP']`
  （高インフレ通貨。名目売上成長がインフレ由来になる）
- `currency_mismatch` が True のとき:
  - flags に「⚠️ 通貨不整合: 財務諸表は{financial_currency}建て・取引はUSD。
    P/S・EV/R等のバリュエーション指標は信頼不能」を追加
  - さらに financial_currency が高インフレ通貨の場合:
    - C2 を FAIL にする（表示: "FAIL (高インフレ通貨{fc}建て・名目成長はインフレ由来)"）
    - flags に「🔥 高インフレ通貨: {fc}建て売上成長率はインフレで水増しされており実質成長を反映しない」
    - tenbagger_score から追加 -10 点
- 実装は独立ヘルパー `_check_currency_mismatch(data) -> tuple` 等にまとめ、
  既存ロジックを汚さないこと

## R6-5: report.py — 信頼不能P/SのN/A表示

総合判定マトリクスの P/S 列: `currency_mismatch` が True の銘柄は「N/A」と表示する
（結果dictに `currency_mismatch` を evaluator で伝播させること。
R6-2 の `*` 表示ロジックとの共存に注意）。

---

## 検証（必ず実施）

1. `python3 -c "import evaluator, fetcher, screener, notifier, report"` でエラーなし
2. `python3 test_china_penalty.py` が通る
3. `python3 -c "from fetcher import fetch_stock_data; d = fetch_stock_data('CEPU'); print(d['currency_mismatch'], d['financial_currency'], d['price_to_sales'])"`
   → True, ARS, 0 になること
4. `python3 screener.py` フル実行で以下を確認:
   - CEPU・VINP の適合度が大幅に下がっている（CEPUはC2 FAILで🟢から転落するはず）
   - 通貨不整合銘柄の P/S 列が N/A 表示
   - USD建て銘柄(DLO, CXT等)には影響がない
5. 生成レポートのパスを最後に報告

## 制約

- R6-1/R6-2を含むラウンド1〜6の実装は壊さない
- コメント・ログは既存と同じ日本語スタイルで

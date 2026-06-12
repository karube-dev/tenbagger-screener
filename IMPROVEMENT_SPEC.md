# 改善実装指示書 ラウンド5（プロダクト価値最重視）

最新レポート（reports/report_20260612_0248.md）の精査で残った問題は3つ。
以下は**実データで検証済み**。再調査不要、実装に集中すること。

検証済みの事実:
- トップ銘柄 WLKP は Westlake Chemical Partners **LP**（MLP）。GLP も LP。
  MLPは分配金重視の器で構造的に株価10倍になりにくく、テンバガースクリーナーの趣旨に反する。
  yfinance の legalType は None なので**銘柄名ベースで判定するしかない**
- FDUS は BDC（Fidus Investment Corporation、industry='Asset Management'）。
  投資会社も同様に趣旨に反する
- 評価到達リストの🟡38銘柄の多くが地方銀行で、BUSE 143%・WSBC 108%・BBT 142%など
  **合併起因の見せかけ売上成長**が高スコアの源泉になっている（銀行の有機的な
  収益成長が50%を超えることは実質ない）
- スクリーナーAPIのフィールド `fiftytwowkpercentchange` は**有効**
  （単位パーセント、50 = +52週で50%上昇。`lt 50` を付けた実測で total=412、
  返ってきた銘柄は全て52週変化率50%未満だった）。
  現状「1年リターン高除外」で30件（取得の25%）のAPI呼び出しが無駄になっている

---

## R5-1: screener.py — LP/MLP・投資会社（BDC）の除外

事前フィルタに追加（ファンド/CEF除外 'fund_excluded' と同じ場所）:
- 銘柄名（data['name']）が以下のいずれかに該当 → スキップ:
  - 単語として ' LP' で終わる、または ' L.P.' を含む（例: 'Westlake Chemical Partners LP',
    'Global Partners LP'）
  - industry が 'Asset Management' かつ 名前に 'Investment Corporation' /
    'Capital Corporation' / 'Capital Corp' を含む（BDCパターン。例: FDUS）
- 漏斗統計キー 'lp_excluded'（表示名: LP/投資会社除外）を追加し、
  report.py の漏斗テーブルに行を追加
- 注意: REIT は除外**しない**（'Trust' では判定しないこと）

## R5-2: fetcher.py — スクリーナークエリに52週変化率条件を追加

`fetch_screener_candidates()` のベース条件に追加:
```python
EquityQuery('lt', ['fiftytwowkpercentchange', config.get('max_one_year_return', 50.0)])
```
- screening config の `max_one_year_return` は既にパーセント単位（50.0）なのでそのまま使う
- 例外時はこの条件なしで再試行（quarterlyrevenuegrowth と同じ try/except パターン）
- screener.py 側の1年リターン事前フィルタ（return_high）は安全網として残す

## R5-3: evaluator.py — 銀行の合併起因成長の検出

industry に 'Bank' を含む銘柄（大文字小文字無視）で revenue_growth > 0.50 の場合:
- C2 を FAIL にする（表示: "FAIL (M&A起因疑義: 銀行の{rg*100:.0f}%成長は合併由来がほぼ確実)"）
- flags に「銀行M&A: 地方銀行の50%超収益成長はほぼ合併起因・有機成長ではない」を追加
- tenbagger_score から -10 点
- 実装場所は `_detect_acquisition_growth` の中に銀行分岐を足すのではなく、
  独立したヘルパー `_is_bank_merger_growth(data) -> bool` を作って C2 判定と
  スコア計算の両方から呼ぶこと（既存のM&A検出ロジックを汚さない）

---

## 検証（必ず実施）

1. `python3 -c "import evaluator, fetcher, screener, notifier, report"` でエラーなし
2. `python3 test_china_penalty.py` が通る
3. `python3 screener.py` フル実行で以下を確認:
   - WLKP・GLP・FDUS のような LP/BDC が評価対象にいない（漏斗の LP/投資会社除外 > 0、
     ただしスクリーナーが返す銘柄は日々変わるため、LP銘柄が今回そもそも来なければ 0 でも可。
     その場合は単体テストで名前判定ロジックを確認すること）
   - 「1年リターン高除外」が前回の30件から大幅減
   - BUSE のような成長率50%超の銀行が🟢/🟡上位にいる場合、C2がFAILになっている
4. 生成レポートのパスを最後に報告

## 制約

- ラウンド1〜4で実装した構造（漏斗統計・バンドサンプリング・🟢スコア下限）は壊さない
- config.yaml と config.yaml.example の整合性を保つ
- コメント・ログは既存と同じ日本語スタイルで

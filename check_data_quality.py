#!/usr/bin/env python3
"""yfinanceのデータ品質を検証：ROCKのアナリスト数・機関数の実測"""
import yfinance as yf

# ROCKのデータを取得
t = yf.Ticker("ROCK")
info = t.info

print("=== ROCK (Gibraltar Industries) yfinance 実データ ===")
print(f"marketCap: ${info.get('marketCap', 0)/1e9:.2f}B")
print()

print("--- アナリスト関連フィールド（全キー） ---")
for k in sorted(info.keys()):
    if 'analyst' in k.lower() or 'rating' in k.lower() or 'recommend' in k.lower():
        print(f"  {k}: {info[k]}")

print()
print("--- 機関投資家・インサイダー関連フィールド（全キー） ---")
for k in sorted(info.keys()):
    if 'institution' in k.lower() or 'holder' in k.lower() or 'insider' in k.lower() or 'held' in k.lower() or 'percent' in k.lower():
        print(f"  {k}: {info[k]}")

print()
print("--- 一般情報 ---")
print(f"  sector: {info.get('sector')}")
print(f"  industry: {info.get('industry')}")
print(f"  revenueGrowth: {info.get('revenueGrowth')}")
print(f"  operatingMargins: {info.get('operatingMargins')}")
print(f"  profitMargins: {info.get('profitMargins')}")
print(f"  trailingPE: {info.get('trailingPE')}")
print(f"  forwardPE: {info.get('forwardPE')}")
print(f"  priceToSalesTrailing12Months: {info.get('priceToSalesTrailing12Months')}")
print(f"  priceToSales: {info.get('priceToSales')}")
print(f"  enterpriseToRevenue: {info.get('enterpriseToRevenue')}")
print(f"  enterpriseToEbitda: {info.get('enterpriseToEbitda')}")

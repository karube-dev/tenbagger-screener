#!/usr/bin/env python3
"""
中国リスクペナルティのテストスクリプト
実際の中国ADRデータを使って evaluate_criteria を直接呼び出し
"""
import sys
import os
sys.path.insert(0, os.path.dirname(__file__))

from evaluator import evaluate_criteria, _is_chinese_company, _calc_china_risk_penalty

# 中国ADRの実データ（Yahoo Financeから取得したもの）
test_stocks = [
    {
        'ticker': 'FINV',
        'name': 'FinVolution Group',
        'sector': 'Financial Services',
        'industry': 'Credit Services',
        'market_cap': 1_167_000_000,
        'price': 4.95,
        'revenue_growth': 0.12,
        'earnings_growth': 0,
        'profit_margins': 0.1658,
        'operating_margins': 0.20,
        'revenue_series': None,
        'fcf_series': None,
        'shares_series': None,
        'net_income_series': None,
        'ocf_series': None,
        'total_revenue': 1_800_000_000,
        'total_debt': 0,
        'cash': 1_000_000_000,
        'beta': 0.37,
        'float_shares': 0,
        'shares_outstanding': 0,
        'insider_ownership': 0.05,
        'institution_ownership': 0.30,
        'short_ratio': 0,
        'recommendation': 'buy',
        'forward_pe': None,
        'peg_ratio': None,
        '52w_high': 10.90,
        '52w_low': 4.35,
        'price_to_sales': 0.69,
        'ev_to_revenue': 0.17,
        'ipo_years': 8.5,
        'analyst_count': 4,
        'institution_count': 50,
        'cash_runway_quarters': None,
        'trailing_pe': 3.99,
        'one_year_return': 38.7,
        # 中国リスク検出用
        'country': 'China',
        'state': 'Shanghai',
        'city': 'Shanghai',
        'exchange': 'NYSE',
        'long_business_summary': 'FinVolution Group operates in the online consumer finance industry in the People\'s Republic of China...',
    },
    {
        'ticker': 'OPRA',
        'name': 'Opera Limited',
        'sector': 'Communication Services',
        'industry': 'Internet Content & Information',
        'market_cap': 1_630_000_000,
        'price': 18.19,
        'revenue_growth': 0.28,
        'earnings_growth': 0,
        'profit_margins': 0.1771,
        'operating_margins': 0.20,
        'revenue_series': None,
        'fcf_series': None,
        'shares_series': None,
        'net_income_series': None,
        'ocf_series': None,
        'total_revenue': 647_000_000,
        'total_debt': 0,
        'cash': 141_000_000,
        'beta': None,
        'float_shares': 0,
        'shares_outstanding': 0,
        'insider_ownership': 0.075,
        'institution_ownership': 0.20,
        'short_ratio': 0,
        'recommendation': 'none',
        'forward_pe': None,
        'peg_ratio': None,
        '52w_high': 21.06,
        '52w_low': 11.71,
        'price_to_sales': 2.63,
        'ev_to_revenue': 2.38,
        'ipo_years': 7.5,
        'analyst_count': 7,
        'institution_count': 120,
        'cash_runway_quarters': None,
        'trailing_pe': 14.43,
        'one_year_return': 54.7,  # これで事前フィルタに引っかかった
        'country': 'Singapore',
        'state': '',
        'city': 'Oslo',
        'exchange': 'NMS',
        'long_business_summary': 'Opera Limited provides mobile and PC web browsers in Ireland, Singapore, the United States, and internationally. The company is a subsidiary of Kunlun Tech Co., Ltd (Beijing, China).',
    },
    {
        'ticker': 'ROCK',  # 比較用：米国企業
        'name': 'Gibraltar Industries',
        'sector': 'Industrials',
        'industry': 'Building Products & Equipment',
        'market_cap': 1_143_000_000,
        'price': 38.55,
        'revenue_growth': 0.446,
        'earnings_growth': 0,
        'profit_margins': 0.05,
        'operating_margins': 0.08,
        'revenue_series': None,
        'fcf_series': None,
        'shares_series': None,
        'net_income_series': None,
        'ocf_series': None,
        'total_revenue': 1_140_000_000,
        'total_debt': 0,
        'cash': 115_000_000,
        'beta': 1.24,
        'float_shares': 0,
        'shares_outstanding': 0,
        'insider_ownership': 0.05,
        'institution_ownership': 0.60,
        'short_ratio': 0,
        'recommendation': 'none',
        'forward_pe': None,
        'peg_ratio': None,
        '52w_high': 75.08,
        '52w_low': 33.56,
        'price_to_sales': 0.99,
        'ev_to_revenue': 2.0,
        'ipo_years': 30,
        'analyst_count': 3,
        'institution_count': 200,
        'cash_runway_quarters': 0.6,
        'trailing_pe': 18.44,
        'one_year_return': 35.7,
        'country': 'United States',
        'state': 'New York',
        'city': 'Buffalo',
        'exchange': 'NMS',
        'long_business_summary': 'Gibraltar Industries manufactures building products and equipment in the United States.',
    }
]

# テスト用config
config = {
    'c1_ideal_market_cap': 1_000_000_000,
    'c1_max_market_cap': 5_000_000_000,
    'c2_ideal_growth': 0.40,
    'min_revenue_growth': 0.15,
    'r4_max_years_loss': 3,
    'r6_min_fcf_margin': -0.10,
    'd1_max_dilution_ratio': 2.0,
    'max_ps_ratio': 15.0,
    'max_ev_revenue': 15.0,
    'max_pe_ratio': 30.0,
    'max_analyst_count': 10,
    'min_cash_runway_quarters': 4,
}

print("=" * 70)
print("  中国リスクペナルティ テスト結果")
print("=" * 70)
print()

for stock in test_stocks:
    ticker = stock['ticker']
    country = stock['country']

    # 検出テスト
    is_china, is_vie, risk_level = _is_chinese_company(stock)
    penalty = _calc_china_risk_penalty(stock)

    print(f"📊 {ticker} ({country})")
    print(f"   中国検出: {'✅ YES' if is_china else '❌ NO'}")
    print(f"   VIE構造:  {'⚠️ YES' if is_vie else '❌ NO'}")
    print(f"   リスクレベル: {risk_level} ({'無関係' if risk_level==0 else '軽度' if risk_level==1 else '中度' if risk_level==2 else '重度'})")
    print(f"   ペナルティ: {penalty:+d}点")

    # スコアリング
    result = evaluate_criteria(stock, config)
    print(f"   適合度: {result['tenbagger_score']}/100")
    print(f"   判定: {result['judgment']}")

    # 中国フラグ表示
    china_flags = [f for f in result['flags'] if '中国' in f or '🇨🇳' in f or '🇭🇰' in f]
    if china_flags:
        print(f"   リスクフラグ:")
        for f in china_flags:
            print(f"     {f}")
    print()

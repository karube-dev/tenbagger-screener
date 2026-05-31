import pandas as pd
import numpy as np
from typing import Dict, List

def evaluate_criteria(data: Dict, config: Dict) -> Dict:
    """テンバガー7条件と偽テンバガー条件を評価"""
    scores = {
        'ticker': data['ticker'],
        'name': data['name'],
        'c_pass': 0,
        'c_total': 7,
        'r_fail': 0,
        'r_total': 7,
        'rf_pass': [],
        'rf_fail': [],
        'd_pass': [],
        'd_fail': [],
        'flags': [],
        'details': {},
    }

    mc = data.get('market_cap', 0) or 0
    rg = data.get('revenue_growth', 0) or 0

    # --- C1: 時価総額 ---
    if mc <= config.get('c1_ideal_market_cap', 1_000_000_000):
        scores['c_pass'] += 1
        scores['details']['C1'] = f"PASS (理想的: ${mc/1e9:.2f}B)"
    elif mc <= config.get('c1_max_market_cap', 10_000_000_000):
        scores['c_pass'] += 1
        scores['details']['C1'] = f"PASS (${mc/1e9:.2f}B)"
    else:
        scores['details']['C1'] = f"FAIL (大きすぎ: ${mc/1e9:.2f}B)"

    # --- C2: 売上成長率 ---
    if rg >= config.get('c2_ideal_growth', 0.40):
        scores['c_pass'] += 1
        scores['details']['C2'] = f"PASS (加速型: {rg*100:.1f}%)"
    elif rg >= config.get('min_revenue_growth', 0.20):
        scores['c_pass'] += 1
        scores['details']['C2'] = f"PASS ({rg*100:.1f}%)"
    else:
        scores['details']['C2'] = f"FAIL ({rg*100:.1f}%)"

    # --- C3: ウォール街の評価 ---
    inst = data.get('institution_ownership', 0) or 0
    rec = data.get('recommendation', 'none')
    if inst < 0.5 or rec in ('hold', 'underperform', 'sell'):
        scores['c_pass'] += 1
        scores['details']['C3'] = "PASS (機関・評価が低め)"
    else:
        scores['details']['C3'] = "FAIL (機関が既に大量保有・要手動確認)"
        scores['flags'].append("C3定性: 本当に市場が「理解していない」か要確認")

    # --- C4: モート ---
    opm = data.get('operating_margins', 0) or 0
    beta = data.get('beta')
    if opm > 0.15 or (beta is not None and beta < 1.2 and opm > 0.05):
        scores['c_pass'] += 1
        scores['details']['C4'] = "PASS (高収益性/独自性の可能性)"
    else:
        scores['details']['C4'] = "FAIL (収益性低・要手動確認)"
        scores['flags'].append("C4定性: モートの実在性を確認")

    # --- C5: 創業者CEO＋自社株保有 ---
    insider = data.get('insider_ownership', 0) or 0
    if insider > 0.1:
        scores['c_pass'] += 1
        scores['details']['C5'] = f"PASS (insider {insider*100:.1f}%)"
    else:
        scores['details']['C5'] = f"FAIL (insider {insider*100:.1f}%・要手動確認)"
        scores['flags'].append("C5定性: CEOが創業者か、大量保有か確認")

    # --- C6: 黒金転換 or 利益急拡大 ---
    ni = data.get('net_income_series')
    profit_flag = False
    if ni is not None and not ni.empty:
        ni_vals = ni.dropna().values
        if len(ni_vals) >= 2:
            if ni_vals[0] > 0 and ni_vals[1] < 0:
                profit_flag = True
                scores['details']['C6'] = "PASS (黒字転換直後の可能性)"
            elif ni_vals[0] > ni_vals[1] > 0:
                profit_flag = True
                scores['details']['C6'] = "PASS (連続黒字・拡大中)"
            elif ni_vals[0] > 0:
                profit_flag = True
                scores['details']['C6'] = "PASS (黒字維持)"
    if not profit_flag:
        ocf = data.get('ocf_series')
        if ocf is not None and not ocf.empty and ocf.iloc[0] > 0:
            scores['c_pass'] += 1
            scores['details']['C6'] = "PASS (営業CF黒字・利益化前)"
        else:
            scores['details']['C6'] = "FAIL (赤字継続の可能性)"
    else:
        scores['c_pass'] += 1

    # --- C7: セクタートレンドの初期性 ---
    sector = data.get('sector', '')
    growth_sectors = ['Technology', 'Healthcare', 'Communication Services']
    if any(s in sector for s in growth_sectors) and mc < config.get('c1_max_market_cap', 10_000_000_000):
        scores['c_pass'] += 1
        scores['details']['C7'] = f"PASS ({sector}・成長セクター)"
    else:
        scores['details']['C7'] = f"FAIL ({sector}・要手動確認)"
        scores['flags'].append("C7定性: 巨大トレンドの初期性を確認")

    # --- R1: 需要の一時性 ---
    rev = data.get('revenue_series')
    if rev is not None and not rev.empty:
        rev_vals = rev.dropna().values
        if len(rev_vals) >= 3:
            g1 = (rev_vals[0] - rev_vals[1]) / abs(rev_vals[1]) if rev_vals[1] != 0 else 0
            g2 = (rev_vals[1] - rev_vals[2]) / abs(rev_vals[2]) if rev_vals[2] != 0 else 0
            if g1 >= g2 * 0.8:
                scores['details']['R1'] = "PASS (成長維持)"
            else:
                scores['r_fail'] += 1
                scores['details']['R1'] = f"FAIL (成長減速: {g1*100:.0f}% vs {g2*100:.0f}%)"
        else:
            scores['details']['R1'] = "PASS (データ不足・要注意)"
    else:
        scores['details']['R1'] = "PASS (データ不足・要手動確認)"
        scores['flags'].append("R1定性: 需要の一時性を確認")

    # --- R2: モートなし/コモディティ化 ---
    if data.get('operating_margins', 0) < 0.05 and data.get('sector') in ('Energy', 'Utilities', 'Consumer Cyclical'):
        scores['r_fail'] += 1
        scores['details']['R2'] = "FAIL (低収益性・競争激しい業界)"
    else:
        scores['details']['R2'] = "PASS"

    # --- R3: 一製品依存 ---
    scores['details']['R3'] = "CHECK (要手動確認)"
    scores['flags'].append("R3定性: 単一製品に70%以上依存していないか確認")

    # --- R4: 3年以上連続赤字 ---
    ni = data.get('net_income_series')
    if ni is not None and not ni.empty:
        ni_vals = ni.dropna().values
        loss_years = sum(1 for v in ni_vals if v < 0)
        if loss_years >= config.get('r4_max_years_loss', 3) and (len(ni_vals) == 0 or ni_vals[0] < 0):
            scores['r_fail'] += 1
            scores['details']['R4'] = f"FAIL ({loss_years}年連続赤字・道筋不明)"
        else:
            scores['details']['R4'] = f"PASS ({loss_years}年赤字)"
    else:
        scores['details']['R4'] = "CHECK (データ不足)"
        scores['flags'].append("R4定性: 黒字化道筋を確認")

    # --- R5: ディスラプションの標的 ---
    scores['details']['R5'] = "CHECK (要手動確認)"
    scores['flags'].append("R5定性: より強いディスラプターが出現していないか確認")

    # --- R6: 利益の質が低い ---
    ocf = data.get('ocf_series')
    ni = data.get('net_income_series')
    if ocf is not None and ni is not None and not ocf.empty and not ni.empty:
        ocf_latest = ocf.iloc[0]
        ni_latest = ni.iloc[0]
        if ocf_latest < ni_latest * 0.5:
            scores['r_fail'] += 1
            scores['details']['R6'] = f"FAIL (OCF {ocf_latest/1e6:.1f}M < NI {ni_latest/1e6:.1f}M)"
        else:
            scores['details']['R6'] = "PASS (OCFと利益整合性あり)"
    else:
        fcf = data.get('fcf_series')
        if fcf is not None and not fcf.empty and fcf.iloc[0] < 0:
            scores['r_fail'] += 1
            scores['details']['R6'] = "FAIL (FCFマイナス)"
        else:
            scores['details']['R6'] = "PASS (FCFデータ不足)"

    # --- R7: 資本集約/キャッシュバーン ---
    fcf = data.get('fcf_series')
    rev = data.get('total_revenue', 0)
    if fcf is not None and not fcf.empty and rev > 0:
        fcf_margin = fcf.iloc[0] / rev
        if fcf_margin < config.get('r6_min_fcf_margin', -0.10):
            scores['r_fail'] += 1
            scores['details']['R7'] = f"FAIL (FCFマージン {fcf_margin*100:.1f}%)"
        else:
            scores['details']['R7'] = f"PASS (FCFマージン {fcf_margin*100:.1f}%)"
    else:
        scores['details']['R7'] = "CHECK (データ不足)"

    # --- 核心フィルター RF1: 需要の一時性 ---
    if scores['details']['R1'].startswith('FAIL'):
        scores['rf_fail'].append('RF1')
    else:
        scores['rf_pass'].append('RF1')

    # --- 核心フィルター RF2: モートの実在性 ---
    if scores['details']['C4'].startswith('FAIL') and scores['details']['R2'].startswith('FAIL'):
        scores['rf_fail'].append('RF2')
        scores['flags'].append("RF2定性: モートの実在性が極めて怪しい")
    else:
        scores['rf_pass'].append('RF2')

    # --- 核心フィルター RF3: 黒字化の道筋 ---
    ni = data.get('net_income_series')
    if ni is not None and not ni.empty:
        ni_vals = ni.dropna().values
        if len(ni_vals) >= 1 and ni_vals[0] > 0:
            scores['rf_pass'].append('RF3')
        elif len(ni_vals) >= 3 and all(v < 0 for v in ni_vals[:3]):
            scores['rf_fail'].append('RF3')
            scores['flags'].append("RF3: 3期連続赤字で黒字化道筋不明")
        else:
            scores['rf_pass'].append('RF3')
    else:
        scores['rf_pass'].append('RF3')

    # --- 希薄化 D1: 発行済株式数の4年間増加率 ---
    shares = data.get('shares_series')
    if shares is not None and not shares.empty:
        s_vals = shares.dropna().values
        if len(s_vals) >= 2:
            ratio = s_vals[0] / s_vals[-1] if s_vals[-1] != 0 else 1
            if ratio > config.get('d1_max_dilution_ratio', 2.0):
                scores['d_fail'].append(f"D1 ({ratio:.1f}x)")
            else:
                scores['d_pass'].append(f"D1 ({ratio:.1f}x)")
        else:
            scores['d_pass'].append("D1 (データ不足)")
    else:
        scores['d_pass'].append("D1 (データ不足・要確認)")

    # --- D2: ストックオプション/転換社債 ---
    scores['d_pass'].append("D2 (要手動確認: 報告書でSO/転換社債残高を確認)")

    # --- D3: 経営陣の自社株売買 ---
    scores['d_pass'].append("D3 (要手動確認: OpenInsider等で確認)")

    # --- 総合判定 ---
    c_score = scores['c_pass']
    r_score = scores['r_fail']
    rf_fail_count = len(scores['rf_fail'])
    d_fail_count = len([x for x in scores['d_fail'] if 'データ不足' not in x and '要手動' not in x])

    if c_score >= 4 and r_score <= 2 and rf_fail_count == 0 and d_fail_count == 0:
        scores['judgment'] = '🟢 投資可'
    elif c_score >= 4 and r_score <= 3 and rf_fail_count <= 1 and d_fail_count <= 1:
        scores['judgment'] = '🟡 様子見'
    else:
        scores['judgment'] = '🔴 除外'

    scores['summary'] = f"C:{c_score}/7 R:{r_score}/7 RF失敗:{rf_fail_count} 希薄化失敗:{d_fail_count}"
    return scores

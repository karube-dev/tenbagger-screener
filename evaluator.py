import pandas as pd
import numpy as np
from typing import Dict, List

# 退屈だがテンバガーが潜む業界（ピーター・リンチ理論）
# ※金融サービスは成長率が低く規制が厳しいため除外
_BORING_SECTORS = [
    'Industrials', 'Materials', 'Utilities', 'Consumer Staples',
    'Real Estate', 'Energy'
]
# 過大評価されやすいセクター
_HYPED_SECTORS = [
    'Technology', 'Communication Services'
]

# セクター別P/S評価基準（各セクターの上位30%を「割安」、下位30%を「割高」とする目安）
_SECTOR_PS_BASELINE = {
    # 業界平均P/Sが低め → 0.5以下で加点、2.0超で減点
    'Industrials':           {'cheap': 0.5, 'expensive': 3.0},
    'Materials':             {'cheap': 0.5, 'expensive': 3.0},
    'Energy':                {'cheap': 0.5, 'expensive': 3.0},
    'Consumer Cyclical':     {'cheap': 0.5, 'expensive': 3.0},
    'Financial Services':    {'cheap': 1.0, 'expensive': 5.0},  # P/S低いのが普通
    'Real Estate':           {'cheap': 1.0, 'expensive': 8.0},
    # 中程度
    'Consumer Staples':      {'cheap': 1.0, 'expensive': 4.0},
    'Utilities':             {'cheap': 1.0, 'expensive': 4.0},
    'Communication Services':{'cheap': 1.5, 'expensive': 6.0},
    # 高めが多い
    'Technology':            {'cheap': 2.0, 'expensive': 10.0},
    'Healthcare':            {'cheap': 2.0, 'expensive': 10.0},
}
_DEFAULT_PS_BASELINE = {'cheap': 1.0, 'expensive': 5.0}

def _get_sector_ps_baseline(sector: str) -> dict:
    """セクター別のP/S評価基準を取得"""
    for key, value in _SECTOR_PS_BASELINE.items():
        if key.lower() in (sector or '').lower():
            return value
    return _DEFAULT_PS_BASELINE

def _detect_acquisition_growth(data: Dict, config: Dict) -> bool:
    """M&A起因の売上成長かどうかを推定"""
    sector = data.get('sector', '')
    revenue_growth = data.get('revenue_growth', 0) or 0
    op_margin = data.get('operating_margins', 0) or 0
    ev_revenue = data.get('ev_to_revenue', 0) or 0
    ps_ratio = data.get('price_to_sales', 0) or 0
    total_debt = data.get('total_debt', 0) or 0
    market_cap = data.get('market_cap', 0) or 0
    profit_margins = data.get('profit_margins', 0) or 0

    # 高成長でなければM&A起因を疑う根拠がない（論理矛盾を防止）
    high_growth = revenue_growth >= 0.30
    if not high_growth:
        return False

    # 工業・素材セクターで突然の高成長 → M&Aの可能性大
    is_mature_sector = any(s in sector for s in ('Industrials', 'Materials', 'Consumer Cyclical', 'Energy'))
    low_margin = op_margin < 0.10
    profit_decline = profit_margins < 0  # 利益率がマイナス
    ev_premium = ev_revenue > ps_ratio * 1.5 if (ev_revenue > 0 and ps_ratio > 0) else False
    high_leverage = total_debt > market_cap * 0.5 if market_cap > 0 else False

    # M&A起因成長のシグナルを総合判定（high_growth は前提条件なので signals から除外）
    signals = sum([
        is_mature_sector,
        low_margin,
        profit_decline,
        ev_premium,
    ])

    return signals >= 2  # 2つ以上該当でM&A起因と判定

def _is_bank_merger_growth(data: Dict) -> bool:
    """銀行の合併起因による見せかけ売上成長を検出
    industry に 'Bank' を含み、revenue_growth > 0.50 の場合、
    有機的な収益成長ではない（合併起因がほぼ確実）と判定する。
    """
    industry = data.get('industry', '') or ''
    revenue_growth = data.get('revenue_growth', 0) or 0

    if 'bank' in industry.lower() and revenue_growth > 0.50:
        return True
    return False

def _is_unreliable_analyst_data(data: Dict) -> bool:
    """yfinanceのアナリストデータが信頼できないかどうかを検出"""
    analyst_count = data.get('analyst_count', 0)
    recommendation = data.get('recommendation', 'none')

    # レコメンデーションが'none'でアナリスト数が0 → データ欠落の可能性
    if recommendation == 'none' and analyst_count == 0:
        return True

    return False

# 中国政府の規制対象となりやすいセクター（過去の実績ベース）
_CHINA_REGULATED_SECTORS = [
    'Education & Training Services',  # 2021年双減政策
    'Internet Content & Information',  # コンテンツ規制
    'Internet Retail',                 # 独占禁止法
    'Credit Services',                 # フィンテック規制
    'Capital Markets',                 # 証券規制
    'Electronic Gaming & Multimedia',  # ゲーム規制
    'Software - Infrastructure',       # データセキュリティ法
]

def _is_chinese_company(data: Dict) -> tuple:
    """
    中国本土企業かVIE構造かを判定。
    Returns: (is_china, is_vie, risk_level)
    - risk_level: 0=無関係, 1=軽度(HK/シンガポール), 2=中度(VIE/中国事業あり), 3=重度(中国本土本社)
    """
    country = data.get('country', '') or ''
    state = data.get('state', '') or ''
    city = data.get('city', '') or ''
    summary = data.get('long_business_summary', '') or ''

    # 本社が中国本土にあるか（country/city/stateベース）
    is_mainland_hq = (
        country == 'China' or
        'china' in country.lower() or
        state in ('Shanghai', 'Beijing', 'Guangdong', 'Zhejiang', 'Shenzhen',
                  'Jiangsu', 'Sichuan', 'Hubei', 'Fujian', 'Hangzhou') or
        city in ('Shanghai', 'Beijing', 'Shenzhen', 'Guangzhou', 'Hangzhou')
    )

    # 事業概要から中国事業を検出（本社は海外だが中国で事業）
    has_china_operations = (
        "People's Republic of China" in summary or
        "China" in summary[:200]
    )

    # VIE構造の検出（ケイマン/BVI登記、中国で事業）
    is_vie = (
        country in ('Cayman Islands', 'Bermuda', 'British Virgin Islands', 'Mauritius') and
        has_china_operations
    )

    # 香港・シンガポール本社
    is_hk_sg = (
        country in ('Hong Kong', 'Singapore') or
        city in ('Hong Kong', 'Singapore')
    )

    # リスクレベル判定（本社所在地を優先）
    if is_mainland_hq:
        return (True, False, 3)  # 重度：中国本土本社
    elif is_vie:
        return (True, True, 2)   # 中度：VIE構造
    elif is_hk_sg and has_china_operations:
        return (True, False, 2)  # 中度：HK/SG本社だが中国事業あり
    elif is_hk_sg and not has_china_operations:
        return (True, False, 1)  # 軽度：HK/SG本社（中国事業なし）

    # 本社が欧米だが、親会社や主要事業が中国（例：OperaのKunlun Tech子会社）
    if has_china_operations:
        # "subsidiary of ... (Beijing, China)" パターン
        if 'beijing' in summary.lower()[:300] or 'shanghai' in summary.lower()[:300]:
            return (True, False, 1)  # 軽度：中国親会社あり

    return (False, False, 0)  # 無関係

def _is_regulated_china_sector(data: Dict) -> bool:
    """過去に中国政府の規制対象となったセクターかどうか"""
    industry = data.get('industry', '') or ''
    sector = data.get('sector', '') or ''

    for regulated in _CHINA_REGULATED_SECTORS:
        if regulated.lower() in industry.lower() or regulated.lower() in sector.lower():
            return True
    return False

def _calc_china_risk_penalty(data: Dict) -> int:
    """
    中国リスクペナルティの計算。
    Returns: ペナルティ点数（0〜-25、負の値が大きいほど危険）
    """
    is_china, is_vie, risk_level = _is_chinese_company(data)

    if risk_level == 0:
        return 0  # 無関係

    penalty = 0

    # 基本ペナルティ（リスクレベル別）
    if risk_level == 3:    # 中国本土
        penalty = -15
    elif risk_level == 2:  # VIE構造
        penalty = -20      # VIEは構造的に最も危険
    elif risk_level == 1:  # HK/シンガポール
        penalty = -8

    # 規制対象セクターなら追加ペナルティ
    if _is_regulated_china_sector(data):
        penalty -= 5

    return max(-25, penalty)  # 下限-25

# R6-4: 高インフレ通貨（名目売上成長がインフレ由来になる通貨）
_HIGH_INFLATION_CURRENCIES = ['ARS', 'TRY', 'VES', 'EGP', 'NGN', 'LBP']


def _check_currency_mismatch(data: Dict) -> tuple:
    """通貨不整合と高インフレ通貨を検出する独立ヘルパー
    Returns: (currency_mismatch, financial_currency, is_high_inflation)
    """
    currency_mismatch = data.get('currency_mismatch', False)
    financial_currency = data.get('financial_currency', '')
    is_high_inflation = financial_currency in _HIGH_INFLATION_CURRENCIES
    return (currency_mismatch, financial_currency, is_high_inflation)


def _is_underappreciated(data: Dict, config: Dict) -> bool:
    """市場が未認識かどうかを多角的に判定"""
    ac = data.get('analyst_count', 999)
    inst_pct = data.get('institution_ownership', 1.0) or 1.0
    rec = data.get('recommendation', 'none')

    max_ac = config.get('max_analyst_count', 10)

    # アナリスト数が閾値以下 → 未認識の可能性大
    if ac <= max_ac:
        return True
    # 機関保有率が低く、アナリスト評価も低い/なし → 未認識
    if inst_pct < 0.30 and rec in ('hold', 'underperform', 'sell', 'none'):
        return True
    return False

def evaluate_criteria(data: Dict, config: Dict) -> Dict:
    """テンバガー7条件と偽テンバガー条件を評価（実用レベル版）"""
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
        'tenbagger_score': 0.0,  # 0〜100のテンバガー適合度
        # レポート表示用の基本情報
        'price': data.get('price', 0) or 0,
        'market_cap': data.get('market_cap', 0) or 0,
        'sector': data.get('sector', 'N/A') or 'N/A',
        'price_to_sales': data.get('price_to_sales', 0) or 0,
        'revenue_growth': data.get('revenue_growth', 0) or 0,
        # R6-1: フォールバック計算フラグ（report.py用に伝播）
        'ps_is_calculated': data.get('ps_is_calculated', False),
        'ev_is_calculated': data.get('ev_is_calculated', False),
        # R6-3: 通貨不整合情報（report.py用に伝播）
        'currency_mismatch': data.get('currency_mismatch', False),
        'financial_currency': data.get('financial_currency', ''),
    }

    mc = data.get('market_cap', 0) or 0
    rg = data.get('revenue_growth', 0) or 0
    ps = data.get('price_to_sales', 0) or 0
    evr = data.get('ev_to_revenue', 0) or 0
    sector = data.get('sector', '')
    ipo_years = data.get('ipo_years')
    runway = data.get('cash_runway_quarters')

    # --- C1: 時価総額 ---
    if mc <= config.get('c1_ideal_market_cap', 1_000_000_000):
        scores['c_pass'] += 1
        scores['details']['C1'] = f"PASS (理想的: ${mc/1e9:.2f}B)"
    elif mc <= config.get('c1_max_market_cap', 5_000_000_000):
        scores['c_pass'] += 1
        scores['details']['C1'] = f"PASS (${mc/1e9:.2f}B)"
    else:
        scores['details']['C1'] = f"FAIL (大きすぎ: ${mc/1e9:.2f}B)"

    # --- C2: 売上成長率（有機的成長のみ評価） ---
    if _is_bank_merger_growth(data):
        # 銀行の50%超収益成長 → 合併起因がほぼ確実
        scores['details']['C2'] = f"FAIL (M&A起因疑義: 銀行の{rg*100:.0f}%成長は合併由来がほぼ確実)"
        scores['flags'].append("銀行M&A: 地方銀行の50%超収益成長はほぼ合併起因・有機成長ではない")
    elif _detect_acquisition_growth(data, config):
        # M&A起因成長 → C2を無効化（買収による見せかけの成長はテンバガーに非該当）
        scores['details']['C2'] = f"FAIL (M&A起因疑義: 買収による売上水増しの可能性 {rg*100:.1f}%)"
        scores['flags'].append("C2無効: 成長率は買収による可能性が高く、有機的成長と認められない")
    elif rg >= config.get('c2_ideal_growth', 0.40):
        scores['c_pass'] += 1
        scores['details']['C2'] = f"PASS (加速型: {rg*100:.1f}%)"
    elif rg >= config.get('min_revenue_growth', 0.15):
        scores['c_pass'] += 1
        scores['details']['C2'] = f"PASS ({rg*100:.1f}%)"
    else:
        scores['details']['C2'] = f"FAIL ({rg*100:.1f}%)"

    # R6-4: 通貨不整合によるC2無効化と高インフレ通貨ペナルティ
    curr_mismatch, fin_currency, is_high_inflation = _check_currency_mismatch(data)
    if curr_mismatch:
        scores['flags'].append(
            f"⚠️ 通貨不整合: 財務諸表は{fin_currency}建て・取引はUSD。"
            f"P/S・EV/R等のバリュエーション指標は信頼不能"
        )
        if is_high_inflation:
            # 高インフレ通貨: C2をFAILに上書き（名目成長はインフレ由来で実質成長を反映しない）
            was_c2_pass = scores['details']['C2'].startswith('PASS')
            scores['details']['C2'] = (
                f"FAIL (高インフレ通貨{fin_currency}建て・名目成長はインフレ由来)"
            )
            if was_c2_pass:
                scores['c_pass'] = max(0, scores['c_pass'] - 1)
            scores['flags'].append(
                f"🔥 高インフレ通貨: {fin_currency}建て売上成長率はインフレで水増しされており実質成長を反映しない"
            )

    # --- C3: ウォール街の未認識性（再設計） ---
    ac = data.get('analyst_count', 0)
    inst_pct = data.get('institution_ownership', 0) or 0
    if _is_unreliable_analyst_data(data):
        # データ不備 → C3を無効化（誤った未認識判定を防ぐ）
        scores['details']['C3'] = f"FAIL (データ不備: yfinanceのアナリストデータ信頼不能・C3判定不可)"
        scores['flags'].append("C3無効: yfinanceデータが不正確で未認識性を判定できない")
    elif _is_underappreciated(data, config):
        scores['c_pass'] += 1
        scores['details']['C3'] = f"PASS (未認識: アナ{ac}・機関保有{inst_pct*100:.0f}%)"
    else:
        scores['details']['C3'] = f"FAIL (既に発見済み: アナ{ac}・機関保有{inst_pct*100:.0f}%)"
        scores['flags'].append("C3定性: 本当に市場が「理解していない」か要確認")

    # --- C4: モート + 割安度（P/S・EV/R） ---
    opm = data.get('operating_margins', 0) or 0
    beta = data.get('beta')
    max_ps = config.get('max_ps_ratio', 15.0)
    max_evr = config.get('max_ev_revenue', 15.0)

    ps_ok = ps > 0 and ps <= max_ps
    evr_ok = evr > 0 and evr <= max_evr

    if (opm > 0.15 or (beta is not None and beta < 1.2 and opm > 0.05)) and ps_ok and evr_ok:
        scores['c_pass'] += 1
        scores['details']['C4'] = f"PASS (収益性+割安 P/S{ps:.1f} EV/R{evr:.1f})"
    elif opm > 0.05 and ps_ok and evr_ok:
        scores['c_pass'] += 1
        scores['details']['C4'] = f"PASS (P/S{ps:.1f} EV/R{evr:.1f}・モート要確認)"
        scores['flags'].append("C4定性: モートの実在性を確認")
    else:
        if not ps_ok:
            scores['details']['C4'] = f"FAIL (P/S {ps:.1f}が高すぎ・夢織り込み済み)"
        elif not evr_ok:
            scores['details']['C4'] = f"FAIL (EV/R {evr:.1f}が高すぎ)"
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

    # --- C6: 黒字転換 or 利益急拡大 ---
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

    # --- C7: セクタートレンドの初期性 + IPOボーナス + 退屈業界ボーナス ---
    c7_pass = False
    growth_sectors = ['Technology', 'Healthcare', 'Communication Services']
    boring_bonus = any(s in sector for s in _BORING_SECTORS)
    hyped_penalty = any(s in sector for s in _HYPED_SECTORS)

    if mc < config.get('c1_max_market_cap', 5_000_000_000):
        # 退屈業界は「競争が少ない=テンバガーの温床」としてボーナス
        if boring_bonus and rg >= 0.15:
            c7_pass = True
            scores['details']['C7'] = f"PASS ({sector}・退屈業界ボーナス)"
        elif any(s in sector for s in growth_sectors):
            # 過大評価されやすい業界は成長率ハードルを上げる
            threshold = 0.50 if hyped_penalty else 0.20
            if rg >= threshold:
                c7_pass = True
                scores['details']['C7'] = f"PASS ({sector}・成長セクター)"
            else:
                scores['details']['C7'] = f"FAIL ({sector}・成長率低すぎ)"
                scores['flags'].append("C7定性: 巨大トレンドの初期性を確認")
        else:
            scores['details']['C7'] = f"FAIL ({sector}・要手動確認)"
            scores['flags'].append("C7定性: 巨大トレンドの初期性を確認")
    else:
        scores['details']['C7'] = f"FAIL ({sector}・時価総額大)"

    if c7_pass:
        scores['c_pass'] += 1

    # IPO後2〜7年ボーナス（テンバガーはこの期間に最も発生）
    if ipo_years is not None and 2 <= ipo_years <= 7:
        scores['c_pass'] = min(scores['c_total'], scores['c_pass'] + 1)
        scores['details']['C7b'] = f"BONUS (IPO後{ipo_years:.1f}年・黄金期)"
        scores['flags'].append(f"IPOボーナス: IPO後{ipo_years:.1f}年は10倍化の黄金期")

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
        if ni_latest > 0:
            # 黒字の場合：OCFがNIの50%未満なら利益の質が低い
            if ocf_latest < ni_latest * 0.5:
                scores['r_fail'] += 1
                scores['details']['R6'] = f"FAIL (OCF {ocf_latest/1e6:.1f}M < NI {ni_latest/1e6:.1f}M * 0.5)"
            else:
                scores['details']['R6'] = "PASS (OCFと利益整合性あり)"
        else:
            # 赤字の場合：OCF >= 0 なら PASS、OCF < 0 かつ OCF < NI なら FAIL
            if ocf_latest >= 0:
                scores['details']['R6'] = "PASS (赤字だがOCF黒字)"
            elif ocf_latest < ni_latest:
                scores['r_fail'] += 1
                scores['details']['R6'] = f"FAIL (赤字でOCFも悪化 OCF {ocf_latest/1e6:.1f}M < NI {ni_latest/1e6:.1f}M)"
            else:
                scores['details']['R6'] = "PASS (OCFがNIより良好)"
    else:
        fcf = data.get('fcf_series')
        if fcf is not None and not fcf.empty and fcf.iloc[0] < 0:
            scores['r_fail'] += 1
            scores['details']['R6'] = "FAIL (FCFマイナス)"
        else:
            scores['details']['R6'] = "PASS (FCFデータ不足)"

    # --- R7: 資本集約/キャッシュバーン + キャッシュランウェイ ---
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

    # キャッシュランウェイ追加チェック
    min_runway = config.get('min_cash_runway_quarters', 4)
    if runway is not None and runway < min_runway:
        scores['r_fail'] += 1
        scores['details']['R7b'] = f"FAIL (キャッシュ{runway:.1f}Q・1年未満)"
        scores['flags'].append(f"R7b: キャッシュランウェイ{runway:.1f}四半期・資金枯渇リスク")
    elif runway is not None:
        scores['details']['R7b'] = f"PASS (キャッシュ{runway:.1f}Q)"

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

    # --- 総合判定（実用レベル版） ---
    c_score = scores['c_pass']
    r_score = scores['r_fail']
    rf_fail_count = len(scores['rf_fail'])
    d_fail_count = len([x for x in scores['d_fail'] if 'データ不足' not in x and '要手動' not in x])

    # テンバガー適合度スコア計算（0〜100）
    base_score = (c_score / scores['c_total']) * 60
    base_score -= (r_score / 7) * 30
    base_score -= rf_fail_count * 10
    base_score -= d_fail_count * 5

    # セクター別P/S評価（工業はP/S 0.9が普通、テックはP/S 5.0が普通）
    if ps > 0:
        baseline = _get_sector_ps_baseline(sector)
        cheap_threshold = baseline['cheap']
        expensive_threshold = baseline['expensive']

        if ps <= cheap_threshold:
            base_score += 10  # セクター内で割安
        elif ps <= cheap_threshold * 2:
            base_score += 5   # セクター内でやや割安
        elif ps >= expensive_threshold:
            base_score -= 15  # セクター内で割高
        elif ps >= expensive_threshold * 0.7:
            base_score -= 5   # セクター内でやや割高
    else:
        base_score -= 10  # P/Sデータ欠落は減点

    if ipo_years is not None and 2 <= ipo_years <= 7:
        base_score += 5
    if boring_bonus:
        base_score += 3

    # R5-3: 銀行の合併起因成長ペナルティ
    if _is_bank_merger_growth(data):
        base_score -= 10
        scores['flags'].append("⚠️ 銀行M&A起因: 地方銀行の50%超収益成長はほぼ合併由来・有機的成長ではない")

    # M&A起因成長フラグ（ROCKのような買収で売上水増しを検出）
    if _detect_acquisition_growth(data, config):
        base_score -= 15
        scores['flags'].append("⚠️ M&A起因成長: 売上高の伸びは買収による可能性あり・オーガニック成長率を要確認")
        scores['flags'].append("→ 買収による売上水増しはテンバガーの本質的成長ではない")

    # yfinanceデータ品質警告
    if _is_unreliable_analyst_data(data):
        base_score -= 5
        scores['flags'].append("⚠️ データ品質: yfinanceのアナリストデータが不正確な可能性あり・目視確認推奨")

    # R6-1: yfinance欠損時の自前計算値フラグ
    if data.get('ps_is_calculated') or data.get('ev_is_calculated'):
        scores['flags'].append("P/S・EV/Rはyfinance欠損のため自前計算値")

    # R6-4: 高インフレ通貨ペナルティ（通貨不整合かつ高インフレ通貨建て財務諸表）
    curr_mismatch2, fin_currency2, is_high_inflation2 = _check_currency_mismatch(data)
    if curr_mismatch2 and is_high_inflation2:
        base_score -= 10

    # P/E割高ペナルティ（成長株はP/Eが高いのが普通だが、極端に高い場合は減点）
    pe = data.get('trailing_pe') or 0
    max_pe = config.get('max_pe_ratio', 30.0)
    if pe > max_pe and pe > 0:
        base_score -= 8
        scores['flags'].append(f"P/E割高: trailing P/E {pe:.1f} > {max_pe}（成長株には高P/Eは普通だが減点）")

    # 中国リスクペナルティ（構造的リスクの反映）
    china_penalty = _calc_china_risk_penalty(data)
    if china_penalty != 0:
        base_score += china_penalty
        is_china, is_vie, risk_level = _is_chinese_company(data)
        country = data.get('country', '')

        if risk_level == 3:
            scores['flags'].append(f"🇨🇳 中国リスク: 中国本土本社（{country}）適合度{china_penalty:+d}点")
            scores['flags'].append("→ 教育(2021)/テック(2021)/DiDi(2022)の政府規制破壊の前例あり")
        elif risk_level == 2:
            if is_vie:
                scores['flags'].append(f"🇨🇳 中国リスク: VIE構造（{country}登記・中国事業）適合度{china_penalty:+d}点")
            else:
                scores['flags'].append(f"🇨🇳 中国リスク: 中国事業依存（{country}登記）適合度{china_penalty:+d}点")
        else:
            scores['flags'].append(f"🇨🇳 中国リスク軽度: 中国関連（{country}登記）適合度{china_penalty:+d}点")
        if _is_regulated_china_sector(data):
            scores['flags'].append("⚠️ 中国政府規制対象セクター（過去に規制破壊の実績あり）")

    scores['tenbagger_score'] = max(0, min(100, round(base_score, 1)))

    # R3-3: 🟢判定にスコア下限を追加（C/R条件を満たしても適合度不足なら🟡に降格）
    min_green_score = config.get('min_green_score', 45)
    if c_score >= 6 and r_score == 0 and rf_fail_count == 0 and d_fail_count == 0:
        if scores['tenbagger_score'] >= min_green_score:
            scores['judgment'] = '🟢 投資可'
        else:
            scores['judgment'] = '🟡 様子見'
            scores['flags'].append(f"適合度スコア{scores['tenbagger_score']}が基準{min_green_score}未満のため様子見に降格")
    elif c_score >= 4 and r_score <= 2 and rf_fail_count <= 1 and d_fail_count <= 1:
        scores['judgment'] = '🟡 様子見'
    else:
        scores['judgment'] = '🔴 除外'

    scores['summary'] = f"C:{c_score}/7 R:{r_score}/7 RF失敗:{rf_fail_count} 希薄化失敗:{d_fail_count} 適合度:{scores['tenbagger_score']}"
    return scores

import yfinance as yf
import pandas as pd
from typing import List, Dict, Optional
import logging
import time

logger = logging.getLogger(__name__)

# フォールバック: Screenerが使えない場合の小型・高成長テンバガー候補
# 実際に上場していて、時価総額$200M〜$5B、売上成長率15%以上の可能性が高い銘柄
# 最終検証日: 2026-06
FALLBACK_TICKERS = [
    # 中国ADR（VIEリスク検証用・先頭に配置して必ず評価対象に）
    "FINV", "VIPS", "TIGR", "TME", "GDS", "ZTO", "JKS", "DQ",
    # SaaS / クラウド / ソフトウェア（小型・未認識）
    "NCNO", "AMPL", "TASK", "BRZE", "ALKT", "AVPT", "BAND", "CALX",
    "DV", "GTLB", "OPRA", "PATH", "QLYS",
    "RNG", "SPT", "YEXT", "ZIP", "DOMO", "GOCO", "RXT",
    # ヘルスケア・バイオテック（小型・高成長）
    "ACAD", "ARWR", "BEAM", "BHVN", "BPMC", "CRNX", "DAWN", "EDIT",
    "FOLD", "IONS", "KYMR", "MLAB", "NEOG", "NTLA",
    "PTCT", "RARE", "RNA", "SRPT", "TMCI", "VCEL",
    # 消費・フード・小売（ニッチ・リージョナル）
    "BJRI", "BOOT", "CAVA", "FRPT", "FIZZ", "GO", "LOVE", "MLKN",
    "OLLI", "PLAY", "PRDO", "RCKY", "SCVL", "SHAK", "SMPL",
    "WING", "CROX", "DECK", "ONON",
    # 産業・製造・インフラ（退屈だが高成長の可能性）
    "AMSC", "ATKR", "BLD", "FELE", "GTLS", "HLIO",
    "JELD", "KWR", "MLI", "NCSM", "ROCK", "SITE", "SPXC",
    "TREX", "AWI", "APOG",
    # クリーンエネルギー・素材（小型）
    "AMRC", "ARRY", "BE", "BEEM", "ENPH", "GEVO", "NOVA",
    "QS", "RUN", "SOL", "OPT", "AMPS",
    # 半導体・ハードウェア（小型）
    "ACLS", "ATOM", "DIOD", "FORM", "IDCC", "KVHI", "MKSI",
    "NANO", "PLAB", "POWI", "RMBS", "SIGM", "SLAB", "SYNA", "UCTT",
    "VECO", "XPER", "AVNW", "NTGR",
    # フィンテック・決済（小型・高成長）
    "AFRM", "COOP", "GLBE", "HOOD", "LC", "OPRT", "SOFI", "UPST",
    # その他成長セクター
    "ETSY", "CHWY", "CVNA", "LMND", "ROOT", "FIGS", "HIPO", "RELY",
    "NET", "CFLT", "DDOG", "SNOW", "S", "MDB", "OKTA",
    "BILL", "TOST", "ZI", "HUBS", "TTD", "APP", "ZETA", "RBLX",
]


# 時価総額バンド別配分比率（モジュール定数）
_MCAP_BAND_RATIOS = [0.5, 0.3, 0.2]  # バンドA:50%, B:30%, C:20%

# R4-1: 投資テーゼに沿った固定境界（C1理想ゾーン $1B未満を確実に捕捉）
_BAND_A_MAX = 1_000_000_000   # バンドA上限: $1B（C1理想ゾーン）
_BAND_B_MAX = 2_500_000_000   # バンドB上限: $2.5B


def _calculate_mcap_bands(min_mcap: int, max_mcap: int) -> list:
    """configのmin/max時価総額から3バンドの境界を計算（固定境界・投資テーゼ準拠）
    バンドA: min〜$1B（C1理想ゾーン）、バンドB: $1B〜$2.5B、バンドC: $2.5B〜max
    """
    return [
        (min_mcap, _BAND_A_MAX),         # バンドA: $200M〜$1B（C1理想ゾーン）
        (_BAND_A_MAX, _BAND_B_MAX),      # バンドB: $1B〜$2.5B
        (_BAND_B_MAX, max_mcap),         # バンドC: $2.5B〜$5B
    ]


def _screen_band(conditions_base: list, band_low: int, band_high: int,
                 max_count: int, sort_asc: bool = False) -> list:
    """単一の時価総額バンドでスクリーニングを実行"""
    from yfinance import EquityQuery

    band_conditions = conditions_base + [
        EquityQuery('gt', ['intradaymarketcap', band_low]),
        EquityQuery('lt', ['intradaymarketcap', band_high]),
    ]
    query = EquityQuery('and', band_conditions)

    tickers = []
    offset = 0
    while len(tickers) < max_count:
        r = yf.screen(query, sortField='intradaymarketcap', sortAsc=sort_asc,
                      size=250, offset=offset)
        if not r or not isinstance(r, dict):
            break

        quotes = r.get('quotes', [])
        if not quotes:
            break

        batch = [q['symbol'] for q in quotes if 'symbol' in q]
        tickers.extend(batch)

        if len(quotes) < 250:
            break
        offset += 250

    return tickers[:max_count]


def fetch_screener_candidates(config: Dict) -> tuple:
    """Yahoo Finance Screenerで候補銘柄を取得 (yfinance 1.4.1 API)
    時価総額3バンドで配分取得し、テンバガー本命ゾーン（小型株）を確実に評価対象にする。
    各バンド内は sortAsc=False（上限側から）でデータ欠損の多い極小銘柄を避ける。
    Returns: (tickers, band_counts) のタプル。
             band_counts は {'bandA': N, 'bandB': N, 'bandC': N} 形式（R3-4）。
    """
    max_c = config.get('max_candidates', 120)
    min_mcap = config.get('min_market_cap', 200_000_000)
    max_mcap = config.get('max_market_cap', 5_000_000_000)

    try:
        from yfinance import EquityQuery

        # 基本条件（exchangeフィルタは試行）
        conditions_base = [
            EquityQuery('eq', ['region', 'us']),
            EquityQuery('gt', ['intradayprice', config['min_stock_price']]),
        ]
        try:
            conditions_base.append(
                EquityQuery('is-in', ['exchange', 'NMS', 'NYQ', 'NGM', 'NCM', 'ASE'])
            )
        except Exception:
            pass

        # R3-1: スクリーナーAPIに売上成長率条件を追加（API無駄撃ち削減）
        try:
            conditions_base.append(
                EquityQuery('gt', ['quarterlyrevenuegrowth.quarterly', config['min_revenue_growth'] * 100])
            )
            logger.info(f"Added screener growth filter: quarterlyrevenuegrowth > {config['min_revenue_growth'] * 100}%")
        except Exception as e:
            logger.warning(f"quarterlyrevenuegrowth.quarterly not available in screener: {e}, skipping growth filter")

        # R5-2: スクリーナークエリに52週変化率条件を追加（1年リターン高除外をAPI側で実施）
        max_1yr = config.get('max_one_year_return', 50.0)
        try:
            conditions_base.append(
                EquityQuery('lt', ['fiftytwowkpercentchange', max_1yr])
            )
            logger.info(f"Added screener 52w change filter: fiftytwowkpercentchange < {max_1yr}%")
        except Exception as e:
            logger.warning(f"fiftytwowkpercentchange not available in screener: {e}, skipping 52w change filter")

        bands = _calculate_mcap_bands(min_mcap, max_mcap)
        all_tickers = []
        band_results = []

        for i, (band_low, band_high) in enumerate(bands):
            ratio = _MCAP_BAND_RATIOS[i]
            band_max = max(1, int(max_c * ratio))
            logger.info(f"Band {i+1}: ${band_low/1e9:.2f}B-${band_high/1e9:.2f}B, target={band_max}")

            try:
                # R4-1: サブバンドサンプリング — 各バンドを下半分・上半分に分割
                # Yahooの時価総額遅延でバンド上限付近に偏る問題を緩和するため、
                # 各サブレンジから quota の半分ずつ sortAsc=False で取得
                band_mid = (band_low + band_high) // 2
                # 各サブレンジの取得上限（band_max ずつで全バンド上限と同量）
                sub_fetch_max = max(1, band_max)

                band_tickers = []
                seen_band = set()

                # 上半分→下半分の順で取得（sortAsc=False で各サブレンジ内の上限側から降順）
                sub_ranges = [
                    (band_mid, band_high, "上半分"),
                    (band_low, band_mid, "下半分"),
                ]
                for sr_low, sr_high, sr_label in sub_ranges:
                    sr_tickers = _screen_band(
                        conditions_base, sr_low, sr_high,
                        max_count=sub_fetch_max,
                        sort_asc=False
                    )
                    for t in sr_tickers:
                        if t not in seen_band:
                            seen_band.add(t)
                            band_tickers.append(t)
                    logger.info(f"Band {i+1} {sr_label} ${sr_low/1e9:.2f}B-${sr_high/1e9:.2f}B: "
                                f"got {len(sr_tickers)} symbols")

                logger.info(f"Band {i+1}: total {len(band_tickers)} symbols (sub-sampled)")
                band_results.append((band_tickers, ratio))
            except Exception as e:
                logger.warning(f"Band {i+1} failed: {e}, skipping")
                continue

        if not band_results:
            logger.warning("All bands failed, using full-range fallback")
            # 全滅時は全範囲クエリでフォールバック
            fallback_conditions = conditions_base + [
                EquityQuery('gt', ['intradaymarketcap', min_mcap]),
                EquityQuery('lt', ['intradaymarketcap', max_mcap]),
            ]
            query = EquityQuery('and', fallback_conditions)
            offset = 0
            while len(all_tickers) < max_c:
                r = yf.screen(query, sortField='intradaymarketcap', sortAsc=False,
                              size=250, offset=offset)
                if not r or not isinstance(r, dict):
                    break
                quotes = r.get('quotes', [])
                if not quotes:
                    break
                batch = [q['symbol'] for q in quotes if 'symbol' in q]
                all_tickers.extend(batch)
                if len(quotes) < 250:
                    break
                offset += 250
            all_tickers = all_tickers[:max_c]
        else:
            # 各バンドの結果を比率に応じてマージ（重複除去、順序はバンドA→B→C）
            seen = set()
            for band_tickers, ratio in band_results:
                band_quota = max(1, int(max_c * ratio))
                added = 0
                for t in band_tickers:
                    if t not in seen:
                        seen.add(t)
                        all_tickers.append(t)
                        added += 1
                        if added >= band_quota:
                            break
            # 不足分を他バンドから補填（重複除去済みの残り）
            remaining_quota = max_c - len(all_tickers)
            if remaining_quota > 0:
                for band_tickers, _ in band_results:
                    for t in band_tickers:
                        if t not in seen and remaining_quota > 0:
                            seen.add(t)
                            all_tickers.append(t)
                            remaining_quota -= 1
                    if remaining_quota <= 0:
                        break

        if all_tickers:
            # R3-2: 優先株・ワラント等の除外（symbolに '-' を含むもの）
            excluded = [t for t in all_tickers if '-' in t]
            if excluded:
                logger.info(f"R3-2: Excluded {len(excluded)} preferred/special securities: {excluded}")
                all_tickers = [t for t in all_tickers if '-' not in t]

            # R3-4: バンド別取得件数を集計
            band_names = ['bandA', 'bandB', 'bandC']
            band_counts = {}
            if band_results:
                for i, (band_tickers, _) in enumerate(band_results):
                    band_name = band_names[i] if i < len(band_names) else f'band{i+1}'
                    band_set = set(band_tickers)
                    band_counts[band_name] = sum(1 for t in all_tickers if t in band_set)
                logger.info(f"Band counts: {band_counts}")

            logger.info(f"Screener returned {len(all_tickers)} candidates via yf.screen()")
            return all_tickers, band_counts

    except Exception as e:
        logger.warning(f"yf.screen() failed: {e}")

    logger.warning("Using fallback ticker list")
    return FALLBACK_TICKERS, {}


def fetch_stock_data(ticker: str) -> Optional[Dict]:
    """個別銘柄の詳細データを取得（テンバガー用拡張版）"""
    try:
        t = yf.Ticker(ticker)
        info = t.info or {}

        # 基本情報がなければスキップ
        if not info.get('marketCap'):
            return None

        # 財務データ取得（エラー時も続行）
        financials = None
        cashflow = None
        balance = None
        quarterly_financials = None
        try:
            financials = t.financials
        except Exception:
            pass
        try:
            cashflow = t.cash_flow
        except Exception:
            pass
        try:
            balance = t.balance_sheet
        except Exception:
            pass
        try:
            quarterly_financials = t.quarterly_financials
        except Exception:
            pass

        # 売上高の推移（直近年次）
        revenue_series = None
        if financials is not None and not financials.empty:
            for key in ('Total Revenue', 'Revenue'):
                if key in financials.index:
                    revenue_series = financials.loc[key]
                    break

        # FCF
        fcf_series = None
        if cashflow is not None and not cashflow.empty:
            for key in ('Free Cash Flow',):
                if key in cashflow.index:
                    fcf_series = cashflow.loc[key]
                    break

        # 発行済株式数の推移
        shares_series = None
        if balance is not None and not balance.empty:
            for key in ('Ordinary Shares Number', 'Common Stock', 'Share Issued'):
                if key in balance.index:
                    shares_series = balance.loc[key]
                    break

        # 純利益推移（年次）
        net_income_series = None
        if financials is not None and not financials.empty:
            for key in ('Net Income', 'NetIncome'):
                if key in financials.index:
                    net_income_series = financials.loc[key]
                    break

        # 営業CF（年次）
        ocf_series = None
        if cashflow is not None and not cashflow.empty:
            for key in ('Operating Cash Flow', 'Total Cash From Operating Activities'):
                if key in cashflow.index:
                    ocf_series = cashflow.loc[key]
                    break

        # --- テンバガー用追加データ ---
        # P/S, EV/Revenue
        price_to_sales = info.get('priceToSalesTrailing12Months') or info.get('priceToSales') or 0
        ev_to_revenue = info.get('enterpriseToRevenue') or 0

        # R6-1: yfinance欠損時のフォールバック計算
        ps_is_calculated = False
        ev_is_calculated = False
        market_cap = info.get('marketCap', 0)
        total_revenue = info.get('totalRevenue', 0)
        total_debt = info.get('totalDebt', 0) or 0
        total_cash = info.get('totalCash', 0) or 0

        # R6-3: 通貨情報の取得と不整合検出
        currency = info.get('currency', '') or ''
        financial_currency = info.get('financialCurrency', '') or ''
        currency_mismatch = False
        if currency and financial_currency and currency != financial_currency:
            currency_mismatch = True
            logger.info(f"{ticker}: 通貨不整合 — currency={currency}, financialCurrency={financial_currency}")

        if currency_mismatch:
            # 通貨不整合時: フォールバック計算をスキップし、yfinance由来のP/S・EV/Rも0にリセット
            # （通貨混在のため意味のあるバリュエーション計算不可）
            price_to_sales = 0
            ev_to_revenue = 0
            logger.info(f"{ticker}: 通貨不整合のためP/S・EV/Rを0にリセット (信頼不能)")
        else:
            if (price_to_sales == 0 or price_to_sales is None) and market_cap > 0 and total_revenue > 0:
                price_to_sales = market_cap / total_revenue
                ps_is_calculated = True
                logger.info(f"{ticker}: P/S フォールバック計算 {price_to_sales:.2f} (market_cap/total_revenue)")

            if (ev_to_revenue == 0 or ev_to_revenue is None) and market_cap > 0 and total_revenue > 0:
                ev_calc = (market_cap + total_debt - total_cash) / total_revenue
                if ev_calc > 0:
                    ev_to_revenue = ev_calc
                    ev_is_calculated = True
                    logger.info(f"{ticker}: EV/R フォールバック計算 {ev_to_revenue:.2f} ((mc+debt-cash)/revenue)")
                else:
                    logger.info(f"{ticker}: EV/R フォールバック計算結果が負({ev_calc:.2f})のため0のまま")

        # IPO日からの経過年数
        ipo_date_str = info.get('ipoDate', '')
        ipo_years = None
        if ipo_date_str:
            try:
                from datetime import datetime
                ipo_dt = datetime.strptime(ipo_date_str, '%Y-%m-%d')
                ipo_years = (datetime.now() - ipo_dt).days / 365.25
            except Exception:
                pass

        # ウォール街の認識度（低いほど未開拓）
        analyst_count = info.get('numberOfAnalystOpinions') or 0

        # キャッシュランウェイ計算（四半期ベース）
        cash_runway_quarters = None
        total_cash = info.get('totalCash', 0) or 0
        if quarterly_financials is not None and not quarterly_financials.empty:
            for key in ('Net Income', 'NetIncome'):
                if key in quarterly_financials.index:
                    q_ni = quarterly_financials.loc[key]
                    q_vals = q_ni.dropna().values
                    if len(q_vals) >= 2:
                        # 直近2四半期の平均損失（マイナス値）
                        avg_quarterly_loss = sum(v for v in q_vals[:2] if v < 0) / max(1, sum(1 for v in q_vals[:2] if v < 0))
                        if avg_quarterly_loss < 0 and total_cash > 0:
                            cash_runway_quarters = total_cash / abs(avg_quarterly_loss)
                    break

        # 1年リターン計算（1年ヒストリカルデータの終値ベース）
        one_year_return = None
        try:
            hist = t.history(period='1y')
            if hist is not None and not hist.empty and len(hist) >= 200:
                earliest_close = hist['Close'].iloc[0]
                latest_close = hist['Close'].iloc[-1]
                if earliest_close > 0:
                    one_year_return = ((latest_close / earliest_close) - 1) * 100
        except Exception:
            pass

        data = {
            'ticker': ticker,
            'name': info.get('shortName', ticker),
            'sector': info.get('sector', 'N/A'),
            'industry': info.get('industry', 'N/A'),
            'market_cap': info.get('marketCap', 0),
            'price': info.get('currentPrice', info.get('regularMarketPrice', 0)),
            'revenue_growth': info.get('revenueGrowth', 0) or 0,
            'earnings_growth': info.get('earningsGrowth', 0) or 0,
            'profit_margins': info.get('profitMargins', 0) or 0,
            'operating_margins': info.get('operatingMargins', 0) or 0,
            'revenue_series': revenue_series,
            'fcf_series': fcf_series,
            'shares_series': shares_series,
            'net_income_series': net_income_series,
            'ocf_series': ocf_series,
            'total_revenue': info.get('totalRevenue', 0),
            'total_debt': info.get('totalDebt', 0),
            'cash': total_cash,
            'beta': info.get('beta'),
            'float_shares': info.get('floatShares', 0),
            'shares_outstanding': info.get('sharesOutstanding', 0),
            'insider_ownership': info.get('heldPercentInsiders', 0) or 0,
            'institution_ownership': info.get('heldPercentInstitutions', 0) or 0,
            'short_ratio': info.get('shortRatio', 0),
            'recommendation': info.get('recommendationKey', 'none'),
            'forward_pe': info.get('forwardPE'),
            'peg_ratio': info.get('pegRatio'),
            '52w_high': info.get('fiftyTwoWeekHigh', 0),
            '52w_low': info.get('fiftyTwoWeekLow', 0),
            # テンバガー拡張
            'price_to_sales': price_to_sales,
            'ev_to_revenue': ev_to_revenue,
            'ipo_years': ipo_years,
            'analyst_count': analyst_count,
            'cash_runway_quarters': cash_runway_quarters,
            # 実用レベル追加フィルタ
            'trailing_pe': info.get('trailingPE') or 0,
            'one_year_return': one_year_return,
            # 地政学リスク検出用
            'country': info.get('country', ''),
            'state': info.get('state', ''),
            'city': info.get('city', ''),
            'exchange': info.get('exchange', ''),
            'long_business_summary': info.get('longBusinessSummary', ''),
            # R6-1: フォールバック計算フラグ
            'ps_is_calculated': ps_is_calculated,
            'ev_is_calculated': ev_is_calculated,
            # R6-3: 通貨不整合検出
            'currency': currency,
            'financial_currency': financial_currency,
            'currency_mismatch': currency_mismatch,
        }
        return data
    except Exception as e:
        logger.warning(f"Failed to fetch {ticker}: {e}")
        return None


def fetch_market_data() -> dict:
    """主要指数・金利・VIXを取得"""
    indices = {
        'S&P 500': '^GSPC',
        'NASDAQ': '^IXIC',
        'VIX': '^VIX',
        '10Y Treasury': '^TNX',
    }
    market = {}
    for name, symbol in indices.items():
        try:
            t = yf.Ticker(symbol)
            info = t.info or {}
            price = info.get('regularMarketPrice') or info.get('previousClose', 0)
            prev = info.get('previousClose') or info.get('regularMarketPreviousClose', price)
            change = price - prev
            change_pct = (change / prev * 100) if prev else 0
            market[name] = {
                'price': price,
                'change': change,
                'change_pct': change_pct,
            }
        except Exception:
            market[name] = None
    return market

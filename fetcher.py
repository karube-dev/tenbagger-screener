import yfinance as yf
import pandas as pd
from typing import List, Dict, Optional
import logging
import time

logger = logging.getLogger(__name__)

# フォールバック: Screenerが使えない場合の代表的小型成長株リスト
# テクノロジー / ヘルスケア / 消費 / フィンテック / 宇宙・国防 / AI 等の多様なセクターをカバー
FALLBACK_TICKERS = [
    # AI / 量子 / 宇宙 / 国防
    "PLTR", "RGTI", "IONQ", "ASTS", "RKLB", "SMCI", "Kratos", "BigBear.ai",
    "LUNR", "REDWIRE", "VORB", "SPCE",
    # バイオテック / ヘルスケア
    "CRSP", "VKTX", "NTRA", "AXSM", "APLS", "ENTA", "MRNA", "CRNX",
    "KYMR", "HALO", "EXEL", "ACAD", "ARWR", "NTLA", "BEAM", "EDIT",
    # SaaS / クラウド / サイバー
    "NET", "CFLT", "GTLB", "DDOG", "SNOW", "S", "MDB", "OKTA",
    "BILL", "DOCS", "TOST", "BRZE", "NCNO", "PCOR", "ZI", "HUBS",
    "PATH", "AI", "U", "RBLX", "TTD", "APP", "ZETA", "DATADOG",
    # ハードウェア / 半導体 / 通信
    "ANET", "FTNT", "PANW", "CRWD", "ZS", "SPLK", "JKS", "ENPH",
    "FSLR", "ARRY", "NOVA", "RUN", "SPWR", "BE", "QS", "ENVX",
    # 消費 / 小売 / フード
    "WING", "CAVA", "SHAK", "FIVE", "TXRH", "MNST", "CELH", "ELF",
    "CROX", "ONON", "DECK", "LULU", "PTON", "BYND", "LMND", "ROOT",
    # フィンテック / 決済
    "GLBE", "HOOD", "SOFI", "AFRM", "UPST", "LC", "OPRT", "MQ",
    # 産業 / 素材 / その他
    "RBLX", "U", "SNAP", "PINS", "ETSY", "CHWY", "CVNA", "VRM",
    "LMND", "ROOT", "HIPO", "FIGS", "EVGO", "CHPT", "BLNK", "VLTA",
]


def fetch_screener_candidates(config: Dict) -> List[str]:
    """Yahoo Finance Screenerで候補銘柄を取得 (yfinance 1.2.0 API)"""
    try:
        from yfinance import EquityQuery

        query = EquityQuery(
            'and', [
                EquityQuery('eq', ['region', 'us']),
                EquityQuery('lt', ['intradaymarketcap', config['max_market_cap']]),
                EquityQuery('gt', ['intradaymarketcap', config['min_market_cap']]),
                EquityQuery('gt', ['revenuegrowth', config['min_revenue_growth']]),
                EquityQuery('gt', ['intradayprice', config['min_stock_price']]),
            ]
        )
        # yfinance 1.2.0+: Screenerクラス → yf.screen()関数
        df = yf.screen(query, sortField='intradaymarketcap', sortAsc=True)
        if df is not None and not df.empty:
            tickers = df['symbol'].tolist()
            max_c = config.get('max_candidates', 80)
            tickers = tickers[:max_c]
            logger.info(f"Screener returned {len(tickers)} candidates via yf.screen()")
            return tickers
    except Exception as e:
        logger.warning(f"yf.screen() failed: {e}")

    # Fallback: 固定リストを使うが、取得失敗した銘柄名を記録
    logger.warning("Using fallback ticker list")
    return FALLBACK_TICKERS


def fetch_stock_data(ticker: str) -> Optional[Dict]:
    """個別銘柄の詳細データを取得"""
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

        # 純利益推移
        net_income_series = None
        if financials is not None and not financials.empty:
            for key in ('Net Income', 'NetIncome'):
                if key in financials.index:
                    net_income_series = financials.loc[key]
                    break

        # 営業CF
        ocf_series = None
        if cashflow is not None and not cashflow.empty:
            for key in ('Operating Cash Flow', 'Total Cash From Operating Activities'):
                if key in cashflow.index:
                    ocf_series = cashflow.loc[key]
                    break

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
            'cash': info.get('totalCash', 0),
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

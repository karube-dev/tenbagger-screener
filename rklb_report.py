#!/usr/bin/env python3
"""
RKLB (Rocket Lab) 週次レポート
毎週金曜 市場クローズ後 (UTC 20:00 / JST 土曜 5:00) に実行
株価・ニュース・業界動向をまとめてDiscord通知
"""
import yfinance as yf
import yaml
import logging
import requests
import subprocess
import json
import re
import os
from pathlib import Path
from datetime import datetime, timedelta
from typing import Dict, List, Optional

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(message)s'
)
logger = logging.getLogger('rklb_report')

# 宇宙セクターの競合/関連銘柄
PEERS = {
    "RKLB": "ロケット打上げ (小型〜中型)",
    "ASTS": "衛星ブロードバンド",
    "LUNR": "月面着陸/輸送",
    "RDW": "衛星部品/製造",
    "SPCE": "宇宙旅行",
    "PL": "衛星画像/データ",
    "BKSY": "衛星画像/防衛",
}


def load_config():
    config_path = Path(__file__).parent / 'config.yaml'
    with open(config_path, 'r', encoding='utf-8') as f:
        return yaml.safe_load(f)


def fetch_stock_data(ticker: str) -> Dict:
    """銘柄データ + 週間値動きを取得"""
    t = yf.Ticker(ticker)
    info = t.info or {}

    # 週間ヒストリー
    hist = t.history(period="5d")
    weekly = {}
    if not hist.empty:
        open_p = float(hist['Open'].iloc[0])
        close_p = float(hist['Close'].iloc[-1])
        high_p = float(hist['High'].max())
        low_p = float(hist['Low'].min())
        change = close_p - open_p
        change_pct = (change / open_p * 100) if open_p else 0
        volume_avg = float(hist['Volume'].mean())
        weekly = {
            'open': open_p,
            'close': close_p,
            'high': high_p,
            'low': low_p,
            'change': change,
            'change_pct': change_pct,
            'volume_avg': volume_avg,
        }

    return {
        'ticker': ticker,
        'name': info.get('shortName', ticker),
        'price': info.get('currentPrice') or info.get('regularMarketPrice', 0),
        'market_cap': info.get('marketCap', 0),
        '50d_avg': info.get('fiftyDayAverage', 0),
        '200d_avg': info.get('twoHundredDayAverage', 0),
        '52w_high': info.get('fiftyTwoWeekHigh', 0),
        '52w_low': info.get('fiftyTwoWeekLow', 0),
        'beta': info.get('beta'),
        'short_ratio': info.get('shortRatio'),
        'short_pct': info.get('shortPercentOfFloat'),
        'insider_pct': info.get('heldPercentInsiders', 0) or 0,
        'institution_pct': info.get('heldPercentInstitutions', 0) or 0,
        'target_mean': info.get('targetMeanPrice'),
        'target_high': info.get('targetHighPrice'),
        'target_low': info.get('targetLowPrice'),
        'recommendation': info.get('recommendationKey', 'none'),
        'num_analysts': info.get('numberOfAnalystOpinions', 0),
        'forward_pe': info.get('forwardPE'),
        'revenue_growth': info.get('revenueGrowth', 0) or 0,
        'total_cash': info.get('totalCash', 0),
        'total_debt': info.get('totalDebt', 0),
        'ebitda': info.get('ebitda', 0),
        'weekly': weekly,
    }


def fetch_rklb_news() -> List[Dict]:
    """RKLBの直近ニュースを取得"""
    try:
        t = yf.Ticker("RKLB")
        news = t.news or []
        recent = []
        cutoff = datetime.now() - timedelta(days=7)
        for item in news[:15]:
            content = item.get('content', {})
            pub_time = content.get('pubDate')
            if pub_time:
                try:
                    dt = datetime.fromisoformat(pub_time.replace('Z', '+00:00'))
                    if dt.replace(tzinfo=None) < cutoff:
                        continue
                except (ValueError, TypeError):
                    pass
            recent.append({
                'title': content.get('title', ''),
                'summary': content.get('summary', ''),
                'source': content.get('provider', {}).get('displayName', ''),
                'url': content.get('canonicalUrl', {}).get('url', ''),
                'pub_date': pub_time,
            })
        return recent[:10]
    except Exception as e:
        logger.warning(f"News fetch failed: {e}")
        return []


def fetch_peer_summary() -> List[Dict]:
    """宇宙セクター競合銘柄の簡易サマリー"""
    peers = []
    for ticker, desc in PEERS.items():
        try:
            d = fetch_stock_data(ticker)
            w = d.get('weekly', {})
            peers.append({
                'ticker': ticker,
                'name': d['name'],
                'desc': desc,
                'price': d['price'],
                'change_pct': w.get('change_pct', 0),
                'market_cap': d['market_cap'],
            })
        except Exception as e:
            logger.warning(f"Peer {ticker} failed: {e}")
    return peers


def send_discord_embed(webhook_url: str, title: str, description: str, fields: list, color: int = 0x00ff00):
    """DiscordにEmbedを送信"""
    if not webhook_url:
        return False
    embed = {
        "title": title,
        "description": description[:4096],
        "color": color,
        "fields": [{"name": str(f['name'])[:256], "value": str(f['value'])[:1024], "inline": bool(f.get('inline', False))} for f in fields],
        "footer": {"text": "RKLB Weekly Report | 投資は自己責任"}
    }
    try:
        resp = requests.post(webhook_url, json={"embeds": [embed]}, timeout=30)
        resp.raise_for_status()
        return True
    except Exception as e:
        logger.error(f"Discord failed: {e}")
        return False


def generate_commentary(rklb: Dict, peers: List[Dict]) -> str:
    """データに基づく考察コメントを生成"""
    w = rklb.get('weekly', {})
    lines = ["**📝 今週の考察**\n"]

    # 週間値動き
    chg = w.get('change_pct', 0)
    if chg > 5:
        lines.append(f"📈 今週は **+{chg:.1f}%** の大幅上昇。")
    elif chg > 0:
        lines.append(f"📈 今週は **+{chg:.1f}%** の上昇。")
    elif chg > -5:
        lines.append(f"📉 今週は **{chg:.1f}%** の下落。")
    else:
        lines.append(f"📉 今週は **{chg:.1f}%** の大幅下落。")

    # 移動平均との関係
    ma50 = rklb.get('50d_avg', 0)
    ma200 = rklb.get('200d_avg', 0)
    price = rklb.get('price', 0)
    if price > ma50 > 0:
        lines.append(f"✅ 株価は50日移動平均 (${ma50:.2f}) を上回って推移。")
    elif ma50 > 0:
        lines.append(f"⚠️ 株価は50日移動平均 (${ma50:.2f}) を下回っている。")
    if ma200 > 0:
        if price > ma200:
            lines.append(f"✅ 200日線 (${ma200:.2f}) は上回っている。長期トレンドは健全。")
        else:
            lines.append(f"🔻 200日線 (${ma200:.2f}) を下回っている。長期トレンドに注意。")

    # 空売り比率
    short = rklb.get('short_pct')
    if short is not None:
        if short > 0.15:
            lines.append(f"🔥 空売り比率 **{short*100:.1f}%** と高水準。ショートスクイズの可能性あり。")
        elif short > 0.08:
            lines.append(f"📊 空売り比率 **{short*100:.1f}%**。やや高め。")

    # アナリスト評価
    rec = rklb.get('recommendation', 'none')
    target = rklb.get('target_mean', 0)
    if target and price:
        upside = (target / price - 1) * 100
        if upside > 30:
            lines.append(f"🎯 アナリスト目標株価 ${target:.2f}（現在比 **+{upside:.0f}%**）。強気コンセンサス。")
        elif upside > 0:
            lines.append(f"🎯 アナリスト目標株価 ${target:.2f}（現在比 **+{upside:.0f}%**）。")

    # 財政状態
    cash = rklb.get('total_cash', 0)
    debt = rklb.get('total_debt', 0)
    if cash > debt * 2 and cash > 0:
        lines.append(f"💰 現金 ${cash/1e6:.0f}M に対し負債 ${debt/1e6:.0f}M。財務基盤は堅牢。")
    elif debt > cash * 2 and debt > 0:
        lines.append(f"⚠️ 負債 ${debt/1e6:.0f}M が現金 ${cash/1e6:.0f}M を超過。財務に注意。")

    # セクター内での相対評価
    lines.append("\n**🌌 宇宙セクター内での立ち位置:**")
    sorted_peers = sorted(peers, key=lambda x: x.get('market_cap', 0), reverse=True)
    for i, p in enumerate(sorted_peers):
        marker = "→" if p['ticker'] == 'RKLB' else "  "
        lines.append(f"{marker} {p['ticker']} (${p['market_cap']/1e9:.1f}B) - {p['desc']} | 週間 {p['change_pct']:+.1f}%")

    return '\n'.join(lines)


def run_llm_analysis(rklb: Dict, news: List[Dict], peers: List[Dict]) -> Optional[str]:
    """opencode CLIでニュース翻訳＋今後の展望総括を生成"""
    # opencode CLIのPATHを確保
    env = os.environ.copy()
    env['PATH'] = env.get('PATH', '') + ':/home/userland/.opencode/bin:/usr/local/bin'

    # プロンプト用にデータを整形
    w = rklb.get('weekly', {})
    news_text = ""
    for n in news[:5]:
        news_text += f"- [{n['source']}] {n['title']}\n  {n['summary'][:150]}\n\n"

    peers_text = ""
    for p in peers:
        peers_text += f"- {p['ticker']}: ${p['price']:.2f} (週間 {p['change_pct']:+.1f}%, 時価総額 ${p['market_cap']/1e9:.1f}B)\n"

    prompt = f"""以下のRKLB (Rocket Lab) 週次レポートを分析し、日本語で簡潔に回答してください。

## 株価データ
- 現在株価: ${rklb['price']:.2f}
- 週間変動: {w.get('change_pct', 0):+.1f}%
- 時価総額: ${rklb['market_cap']/1e9:.2f}B
- 50日MA: ${rklb.get('50d_avg', 0):.2f}, 200日MA: ${rklb.get('200d_avg', 0):.2f}
- 空売り比率: {rklb.get('short_pct', 0)*100:.1f}%
- アナリスト目標株価: ${rklb.get('target_mean', 0):.2f}

## 今週のニュース
{news_text}

## 宇宙セクター競合
{peers_text}

以下の2点を出力してください：

### 1. ニュース要約（日本語）
上記ニュースの重要ポイントを日本語で簡潔に要約（3〜5項目）

### 2. 今後の展望
データとニュースを踏まえて、RKLBの今後1〜3ヶ月の株価展望を3〜5行で総括。
具体的なカタリスト（打上げ予定・決算・契約発表等）があれば言及すること。
強気材料と弱気材料のバランスも示すこと。"""

    cmd = [
        "opencode", "run",
        "--dangerously-skip-permissions",
        "--model", "opencode-go/deepseek-v4-flash",
        "--format", "json",
    ]

    try:
        result = subprocess.run(
            cmd, input=prompt, capture_output=True, text=True,
            timeout=180, env=env,
        )
        if result.returncode != 0:
            logger.warning(f"opencode CLI failed: {result.stderr[:200]}")
            return None

        # JSON Linesからテキスト抽出
        parts = []
        for line in result.stdout.strip().split('\n'):
            line = line.strip()
            if not line or not line.startswith('{'):
                continue
            try:
                evt = json.loads(line)
            except json.JSONDecodeError:
                continue
            part = evt.get('part')
            if isinstance(part, dict) and 'text' in part:
                parts.append(part['text'])

        if parts:
            parts.sort(key=len, reverse=True)
            return parts[0]
        return None
    except subprocess.TimeoutExpired:
        logger.warning("opencode CLI timed out")
        return None
    except FileNotFoundError:
        logger.warning("opencode not found in PATH")
        return None
    except Exception as e:
        logger.warning(f"LLM analysis failed: {e}")
        return None


def main():
    logger.info("=== RKLB Weekly Report ===")
    config = load_config()
    webhook_url = config.get('discord', {}).get('webhook_url', '')

    # RKLBデータ取得
    logger.info("Fetching RKLB data...")
    rklb = fetch_stock_data("RKLB")
    w = rklb.get('weekly', {})

    # ニュース取得
    logger.info("Fetching RKLB news...")
    news = fetch_rklb_news()

    # 競合銘柄取得
    logger.info("Fetching peer data...")
    peers = fetch_peer_summary()

    # --- Discord通知 1通目: 基本レポート ---
    description = (
        f"**RKLB 週次レポート** | {datetime.now().strftime('%Y-%m-%d')}\n"
        f"株価: **${rklb['price']:.2f}** | 週間変動: **{w.get('change_pct', 0):+.2f}%**\n"
        f"時価総額: **${rklb['market_cap']/1e9:.2f}B** | 出来高平均: {w.get('volume_avg', 0)/1e6:.1f}M\n"
    )

    fields = [
        {"name": "📊 週間値動き", "value": f"始値: ${w.get('open', 0):.2f}\n終値: ${w.get('close', 0):.2f}\n高値: ${w.get('high', 0):.2f}\n安値: ${w.get('low', 0):.2f}\n変動: **{w.get('change', 0):+.2f} ({w.get('change_pct', 0):+.2f}%)**", "inline": True},
        {"name": "📈 テクニカル", "value": f"50日MA: ${rklb['50d_avg']:.2f}\n200日MA: ${rklb['200d_avg']:.2f}\n52週高: ${rklb['52w_high']:.2f}\n52週安: ${rklb['52w_low']:.2f}\nβ: {rklb.get('beta', 'N/A')}", "inline": True},
        {"name": "🔍 センチメント", "value": f"空売り比率: {rklb.get('short_pct', 0)*100:.1f}%\nInsider保有: {rklb['insider_pct']*100:.1f}%\n機関保有: {rklb['institution_pct']*100:.1f}%\nアナリスト: {rklb['recommendation']} ({rklb['num_analysts']}名)", "inline": True},
        {"name": "🎯 アナリスト目標", "value": f"中央値: ${rklb.get('target_mean', 0):.2f}\n高値: ${rklb.get('target_high', 0):.2f}\n安値: ${rklb.get('target_low', 0):.2f}\nForward PE: {rklb.get('forward_pe', 'N/A')}", "inline": True},
        {"name": "💼 財務", "value": f"現金: ${rklb['total_cash']/1e6:.0f}M\n負債: ${rklb['total_debt']/1e6:.0f}M\nEBITDA: ${rklb['ebitda']/1e6:.0f}M\n売上成長: {rklb['revenue_growth']*100:.1f}%", "inline": True},
        {"name": "💡 考察", "value": generate_commentary(rklb, peers)[:1000], "inline": False},
    ]

    send_discord_embed(webhook_url, "🚀 RKLB 週次レポート", description, fields, 0x9b59b6)

    # --- Discord通知 2通目: ニュース ---
    if news:
        news_fields = []
        for n in news[:8]:
            pub = n.get('pub_date', '')[:10] if n.get('pub_date') else ''
            news_fields.append({
                "name": f"📰 {pub} - {n['source']}",
                "value": f"[{n['title']}]({n['url']})\n{n['summary'][:200]}",
                "inline": False
            })
        send_discord_embed(
            webhook_url,
            "📰 RKLB 今週のニュース",
            f"直近7日間の主要ニュース（{len(news)}件）",
            news_fields,
            0x1abc9c
        )

    # --- Discord通知 3通目: LLM分析（日本語ニュース + 総括） ---
    logger.info("Running LLM analysis (news translation + outlook)...")
    llm_result = run_llm_analysis(rklb, news, peers)
    if llm_result and len(llm_result) > 20:
        if len(llm_result) > 3800:
            llm_result = llm_result[:3800] + "\n\n（文字数制限のため省略）"
        send_discord_embed(
            webhook_url,
            "🧠 RKLB 日本語ニュース要約 + 今後の展望",
            llm_result,
            [],
            0xe74c3c
        )
        logger.info("LLM analysis sent to Discord")
    else:
        logger.warning("LLM analysis empty or failed, skipping 3rd notification")

    logger.info(f"Report sent. News: {len(news)}, Peers: {len(peers)}")
    logger.info("=== RKLB Weekly Report Finished ===")
    return 0


if __name__ == '__main__':
    import sys
    sys.exit(main())

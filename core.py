"""
Shared data loaders, NSE F&O lot sizes, time utilities, and live Google News RSS sentiment.
Practice / analysis only. No real orders are ever placed.
"""
import datetime as dt
from email.utils import parsedate_to_datetime
import json
import os
import re
import xml.etree.ElementTree as ET
from urllib.parse import quote
from zoneinfo import ZoneInfo

import pandas as pd
import requests
import yfinance as yf

from indicators import rsi  # re-exported for backtest.py

IST = ZoneInfo("Asia/Kolkata")
BASE = os.path.dirname(os.path.abspath(__file__))
UNIVERSE_CACHE = os.path.join(BASE, "universe_cache.txt")
LOT_CACHE = os.path.join(BASE, "lot_sizes.json")
STOCKS_FILE = os.path.join(BASE, "stocks.txt")
UA = {"User-Agent": "Mozilla/5.0"}

FO_URL = "https://nsearchives.nseindia.com/content/fo/fo_mktlots.csv"
NOT_STOCKS = {"NIFTY", "BANKNIFTY", "FINNIFTY", "MIDCPNIFTY", "NIFTYNXT50", "SYMBOL", "UNDERLYING"}

DEFAULT_INDEX_LOTS = {
    "NIFTY 50": 65,
    "BANK NIFTY": 30,
    "FINNIFTY": 60,
    "MIDCPNIFTY": 120,
    "NIFTY NEXT 50": 25,
    "SENSEX": 20,
    "CRUDE OIL": 100,
}

NSE_INDEX_LOT_MAP = {
    "NIFTY": "NIFTY 50",
    "BANKNIFTY": "BANK NIFTY",
    "FINNIFTY": "FINNIFTY",
    "MIDCPNIFTY": "MIDCPNIFTY",
    "NIFTYNXT50": "NIFTY NEXT 50",
}


# ---------------------------------------------------------------- time
def now_ist() -> dt.datetime:
    """Return current IST datetime."""
    return dt.datetime.now(IST)


def market_open(now=None) -> bool:
    """Return True when NSE regular trading is open (Mon-Fri 09:15-15:30 IST)."""
    now = now or now_ist()
    return now.weekday() < 5 and dt.time(9, 15) <= now.time() <= dt.time(15, 30)


def minutes_since_open(now) -> int:
    """Return elapsed minutes since 09:15 IST."""
    return (now.hour * 60 + now.minute) - (9 * 60 + 15)


# ---------------------------------------------------------------- universe & lot sizes
def _read_list(path):
    out = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            s = line.strip()
            if s and not s.startswith("#"):
                out.append(s)
    return out


def _save_lot_cache(lots: dict[str, int]):
    try:
        with open(LOT_CACHE, "w", encoding="utf-8") as f:
            json.dump(lots, f, indent=2)
    except Exception:
        pass


def load_lot_sizes() -> dict[str, int]:
    """Return mapping of symbol/index name -> NSE F&O lot size."""
    lots = dict(DEFAULT_INDEX_LOTS)
    if os.path.exists(LOT_CACHE):
        try:
            with open(LOT_CACHE, encoding="utf-8") as f:
                cached = json.load(f)
            if isinstance(cached, dict):
                lots.update({str(k): int(v) for k, v in cached.items() if int(v) > 0})
        except Exception:
            pass
    return lots


def load_fast_stocks():
    """Return top 50 liquid NSE F&O symbols from stocks.txt instantaneously."""
    return _read_list(STOCKS_FILE)


def load_universe():
    """Return (list of NSE F&O symbols, source label) and refresh lot_sizes.json."""
    syms = []
    lots = dict(DEFAULT_INDEX_LOTS)
    try:
        r = requests.get(FO_URL, headers=UA, timeout=15)
        r.raise_for_status()
        for line in r.text.splitlines():
            parts = [p.strip() for p in line.split(",")]
            if len(parts) < 2:
                continue
            sym = parts[1]
            lot_val = None
            if len(parts) > 2 and parts[2].isdigit():
                lot_val = int(parts[2])
            if sym in NSE_INDEX_LOT_MAP and lot_val:
                lots[NSE_INDEX_LOT_MAP[sym]] = lot_val
            if (
                re.fullmatch(r"[A-Z0-9&\-]{1,20}", sym)
                and sym not in NOT_STOCKS
                and not sym.startswith("NIFTY")
            ):
                syms.append(sym)
                if lot_val:
                    lots[sym] = lot_val
        syms = list(dict.fromkeys(syms))
    except Exception:
        syms = []

    if len(syms) >= 100:
        with open(UNIVERSE_CACHE, "w", encoding="utf-8") as f:
            f.write("\n".join(syms))
        _save_lot_cache(lots)
        return syms, "Official NSE F&O list (%d stocks)" % len(syms)
    if os.path.exists(UNIVERSE_CACHE):
        s = _read_list(UNIVERSE_CACHE)
        return s, "Saved NSE F&O list (%d stocks)" % len(s)
    s = _read_list(STOCKS_FILE)
    return s, "Backup list from stocks.txt (%d stocks)" % len(s)


# ---------------------------------------------------------------- price downloads
def _split(df, symbols):
    out = {}
    if df is None or df.empty:
        return out
    if isinstance(df.columns, pd.MultiIndex):
        top = set(df.columns.get_level_values(0))
        for s in symbols:
            k = s + ".NS"
            if k in top:
                d = df[k].dropna(subset=["Close"])
                if not d.empty:
                    out[s] = d
    else:
        d = df.dropna(subset=["Close"])
        if not d.empty and symbols:
            out[symbols[0]] = d
    return out


def _download_chunk(chunk, period, interval):
    tickers = [s + ".NS" for s in chunk]
    try:
        df = yf.download(
            tickers,
            period=period,
            interval=interval,
            group_by="ticker",
            auto_adjust=True,
            threads=True,
            progress=False,
        )
        return _split(df, chunk)
    except Exception:
        return {}


def download(symbols, period, interval, retry_missing: bool = True):
    """Download NSE OHLCV prices from Yahoo Finance (~15m delayed), avoiding rate-limit bursts."""
    result = {}
    symbols = list(symbols)
    for i in range(0, len(symbols), 80):
        chunk = symbols[i:i + 80]
        result.update(_download_chunk(chunk, period, interval))

    if retry_missing:
        missing = [s for s in symbols if s not in result]
        if 0 < len(missing) <= 40:
            for i in range(0, len(missing), 15):
                result.update(_download_chunk(missing[i:i + 15], period, interval))
    return result


# ---------------------------------------------------------------- live news & sentiment
POSITIVE = set(
    """surge surges rally rallies gain gains jumps jump record profit profits upgrade upgraded beats
    wins win order orders growth strong rises rise soars bullish dividend expansion boost approval
    breakout highs outpaces""".split()
)
NEGATIVE = set(
    """fraud probe raid lawsuit loss losses falls fall plunge plunges slump downgrade downgraded penalty
    fine default crash scam ban resigns selloff weak decline declines drops drop tumbles sinks concern
    warning layoffs cut cuts slashes investigation breakdown""".split()
)


def _score_headline(title: str):
    words = re.findall(r"[a-z]+", title.lower())
    pos = [w for w in words if w in POSITIVE]
    neg = [w for w in words if w in NEGATIVE]
    sc = len(pos) - len(neg)
    label = "positive" if sc > 0 else "negative" if sc < 0 else "neutral"
    return label, sc


def _format_pubdate(raw_date: str) -> str:
    if not raw_date:
        return ""
    try:
        parsed = parsedate_to_datetime(raw_date)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=dt.timezone.utc)
        return parsed.astimezone(IST).strftime("%d %b, %H:%M IST")
    except Exception:
        return raw_date[:16]


def news_details(query: str, max_items: int = 8):
    """Fetch live Google News RSS items and return (overall_label, net_score, articles)."""
    url = "https://news.google.com/rss/search?q=%s&hl=en-IN&gl=IN&ceid=IN:en" % quote(query)
    try:
        r = requests.get(url, headers=UA, timeout=8)
        r.raise_for_status()
        root = ET.fromstring(r.content)
        items = list(root.iter("item"))[:max_items]
    except Exception:
        return "unknown", 0, []

    articles = []
    total_score = 0
    for item in items:
        title = item.findtext("title") or ""
        link = item.findtext("link") or ""
        pub_raw = item.findtext("pubDate") or ""
        src_el = item.find("source")
        source = src_el.text.strip() if src_el is not None and src_el.text else "Google News"
        label, sc = _score_headline(title)
        total_score += sc
        articles.append(
            {
                "title": title,
                "link": link,
                "source": source,
                "published": _format_pubdate(pub_raw),
                "sentiment": label,
            }
        )
    overall = "positive" if total_score > 0 else "negative" if total_score < 0 else "neutral"
    return overall, total_score, articles


def news_sentiment(symbol: str):
    """Return (overall_label, headline_titles) for compatibility."""
    label, _, articles = news_details(symbol + " share NSE", max_items=8)
    return label, [a["title"] for a in articles]

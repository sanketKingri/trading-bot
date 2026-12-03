"""
The brain of the bot: data download, scanner, news check and the dummy-money trader.
No real orders are ever placed. Everything here is paper trading.
"""
import csv
import datetime as dt
import json
import math
import os
import re
import xml.etree.ElementTree as ET
from urllib.parse import quote
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import requests
import yfinance as yf

import config

IST = ZoneInfo("Asia/Kolkata")
BASE = os.path.dirname(os.path.abspath(__file__))
STATE_FILE = os.path.join(BASE, "paper_state.json")
TRADES_FILE = os.path.join(BASE, "trades.csv")
UNIVERSE_CACHE = os.path.join(BASE, "universe_cache.txt")
STOCKS_FILE = os.path.join(BASE, "stocks.txt")
UA = {"User-Agent": "Mozilla/5.0"}


# ---------------------------------------------------------------- time
def now_ist():
    return dt.datetime.now(IST)


def market_open(now=None):
    now = now or now_ist()
    return now.weekday() < 5 and dt.time(9, 15) <= now.time() <= dt.time(15, 30)


def minutes_since_open(now):
    return (now.hour * 60 + now.minute) - (9 * 60 + 15)


# ---------------------------------------------------------------- stock list
FO_URL = "https://nsearchives.nseindia.com/content/fo/fo_mktlots.csv"
NOT_STOCKS = {"NIFTY", "BANKNIFTY", "FINNIFTY", "MIDCPNIFTY", "NIFTYNXT50", "SYMBOL", "UNDERLYING"}


def _read_list(path):
    out = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            s = line.strip()
            if s and not s.startswith("#"):
                out.append(s)
    return out


def load_universe():
    """Returns (list of NSE symbols, text saying where the list came from)."""
    syms = []
    try:
        r = requests.get(FO_URL, headers=UA, timeout=15)
        r.raise_for_status()
        for line in r.text.splitlines():
            parts = [p.strip() for p in line.split(",")]
            if len(parts) > 1 and re.fullmatch(r"[A-Z0-9&\-]{1,20}", parts[1]) and parts[1] not in NOT_STOCKS:
                syms.append(parts[1])
        syms = list(dict.fromkeys(syms))
    except Exception:
        syms = []
    if len(syms) >= 100:
        with open(UNIVERSE_CACHE, "w", encoding="utf-8") as f:
            f.write("\n".join(syms))
        return syms, "Official NSE F&O list (%d stocks)" % len(syms)
    if os.path.exists(UNIVERSE_CACHE):
        s = _read_list(UNIVERSE_CACHE)
        return s, "Saved copy of the NSE F&O list (%d stocks)" % len(s)
    s = _read_list(STOCKS_FILE)
    return s, "Backup list from stocks.txt (%d stocks). Could not reach NSE." % len(s)


# ---------------------------------------------------------------- prices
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


def download(symbols, period, interval):
    """Free Yahoo Finance data. NSE prices are delayed by about 15 minutes."""
    result = {}
    symbols = list(symbols)
    for i in range(0, len(symbols), 80):
        chunk = symbols[i:i + 80]
        tickers = [s + ".NS" for s in chunk]
        df = yf.download(tickers, period=period, interval=interval, group_by="ticker",
                         auto_adjust=True, threads=True, progress=False)
        result.update(_split(df, chunk))
    return result


# ---------------------------------------------------------------- indicators
def rsi(close, n=14):
    delta = close.diff()
    up = delta.clip(lower=0)
    down = -delta.clip(upper=0)
    avg_up = up.ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
    avg_down = down.ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
    rs = avg_up / avg_down.replace(0, np.nan)
    out = 100 - 100 / (1 + rs)
    return out.where(avg_down != 0, 100.0)


def scan(daily, now=None):
    """Checks every stock against the buy rules. Returns one row per stock."""
    now = now or now_ist()
    rows = []
    for sym, df in daily.items():
        if len(df) < config.MA_DAYS + 2:
            continue
        close, vol = df["Close"], df["Volume"]
        last_date = df.index[-1].date()
        live = market_open(now) and last_date == now.date()
        frac = min(1.0, max(0.1, minutes_since_open(now) / 375)) if live else 1.0
        avg_vol = vol.iloc[-(config.MA_DAYS + 1):-1].mean()
        rel_vol = vol.iloc[-1] / (avg_vol * frac) if avg_vol and avg_vol > 0 else np.nan
        ma = close.rolling(config.MA_DAYS).mean().iloc[-1]
        r = rsi(close, config.RSI_DAYS).iloc[-1]
        price = close.iloc[-1]
        above, vol_ok = bool(price > ma), bool(rel_vol > 1)
        rsi_ok = bool(config.RSI_MIN <= r <= config.RSI_MAX)
        rows.append(dict(
            symbol=sym, price=round(float(price), 2), ma20=round(float(ma), 2),
            rsi=round(float(r), 1), rel_volume=round(float(rel_vol), 2),
            above_ma=above, volume_ok=vol_ok, rsi_ok=rsi_ok,
            signal=above and vol_ok and rsi_ok, data_date=str(last_date)))
    df = pd.DataFrame(rows)
    if df.empty:
        return df
    return df.sort_values(["signal", "rel_volume"], ascending=[False, False]).reset_index(drop=True)


# ---------------------------------------------------------------- news (very simple)
POSITIVE = set("""surge surges rally rallies gain gains jumps jump record profit profits upgrade upgraded beats
wins win order orders growth strong rises rise soars bullish dividend expansion boost approval""".split())
NEGATIVE = set("""fraud probe raid lawsuit loss losses falls fall plunge plunges slump downgrade downgraded penalty
fine default crash scam ban resigns selloff weak decline declines drops drop tumbles sinks concern warning
layoffs cut cuts slashes investigation""".split())


def news_sentiment(symbol):
    """Reads the latest Google News headlines. Returns (label, headlines).
    Label is positive / negative / neutral / unknown. This is a simple word count, not real AI."""
    url = "https://news.google.com/rss/search?q=%s&hl=en-IN&gl=IN&ceid=IN:en" % quote(symbol + " share NSE")
    try:
        r = requests.get(url, headers=UA, timeout=10)
        root = ET.fromstring(r.content)
        titles = [i.findtext("title") or "" for i in root.iter("item")][:8]
    except Exception:
        return "unknown", []
    score = 0
    for t in titles:
        words = re.findall(r"[a-z]+", t.lower())
        score += sum(w in POSITIVE for w in words) - sum(w in NEGATIVE for w in words)
    label = "positive" if score > 0 else "negative" if score < 0 else "neutral"
    return label, titles


# ---------------------------------------------------------------- dummy-money account
def default_state(capital):
    return {"start_capital": float(capital), "cash": float(capital), "positions": [], "day": "",
            "day_start_equity": float(capital), "trades_today": 0, "last_run": "", "halted": False, "log": []}


def save_state(state):
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=2)


def load_state():
    if not os.path.exists(STATE_FILE):
        s = default_state(config.START_CAPITAL)
        save_state(s)
        return s
    with open(STATE_FILE, encoding="utf-8") as f:
        return json.load(f)


def reset_account(capital):
    s = default_state(capital)
    save_state(s)
    if os.path.exists(TRADES_FILE):
        os.remove(TRADES_FILE)
    return s


def equity(state, prices):
    return state["cash"] + sum(p["qty"] * prices.get(p["symbol"], p["entry"]) for p in state["positions"])


def _note(state, now, text):
    state["log"].append("%s  %s" % (now.strftime("%d %b %H:%M"), text))
    state["log"] = state["log"][-60:]


def _log_trade(now, sym, side, qty, price, reason, pnl):
    new = not os.path.exists(TRADES_FILE)
    with open(TRADES_FILE, "a", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        if new:
            w.writerow(["time", "symbol", "side", "qty", "price", "reason", "pnl_rs"])
        w.writerow([now.strftime("%Y-%m-%d %H:%M"), sym, side, qty, round(price, 2), reason,
                    "" if pnl is None else round(pnl, 2)])


def _bars_after(df, t):
    d = df.copy()
    idx = d.index
    d.index = idx.tz_localize(IST) if idx.tz is None else idx.tz_convert(IST)
    return d[d.index > t]


def _close(state, pos, price, reason, now):
    gross = pos["qty"] * price
    cost = gross * config.COST_PCT_PER_SIDE
    state["cash"] += gross - cost
    pnl = (price - pos["entry"]) * pos["qty"] - pos["entry_cost"] - cost
    state["positions"].remove(pos)
    _log_trade(now, pos["symbol"], "SELL", pos["qty"], price, reason, pnl)
    _note(state, now, "SOLD %s x%d at %.2f (%s). P&L Rs %.2f" % (pos["symbol"], pos["qty"], price, reason, pnl))


def manage_exits(state, intraday, prices, now):
    for pos in list(state["positions"]):
        entry_time = dt.datetime.fromisoformat(pos["entry_time"])
        df = intraday.get(pos["symbol"])
        done = False
        if df is not None and not df.empty:
            for _, bar in _bars_after(df, entry_time).iterrows():
                if bar["Low"] <= pos["stop"]:          # stop first: the careful assumption
                    _close(state, pos, pos["stop"], "Stop loss hit", now)
                    done = True
                    break
                if bar["High"] >= pos["target"]:
                    _close(state, pos, pos["target"], "Target hit", now)
                    done = True
                    break
        if not done:
            square = (now.time() >= dt.time(*config.SQUARE_OFF) or not market_open(now)
                      or entry_time.date() != now.date())
            if square:
                _close(state, pos, prices.get(pos["symbol"], pos["entry"]), "Square-off (3:15 pm / market closed)", now)


def maybe_enter(state, signals, prices, now, news_fn):
    if not market_open(now):
        return
    if minutes_since_open(now) < config.NO_TRADE_FIRST_MINUTES or now.time() >= dt.time(*config.LAST_ENTRY):
        return
    eq = equity(state, prices)
    if eq - state["day_start_equity"] <= -config.DAILY_LOSS_LIMIT_PCT * state["day_start_equity"]:
        if not state["halted"]:
            state["halted"] = True
            _note(state, now, "Daily loss limit reached. No more buying today.")
        return
    held = {p["symbol"] for p in state["positions"]}
    for _, row in signals[signals["signal"]].iterrows():
        if state["trades_today"] >= config.MAX_TRADES_PER_DAY:
            break
        sym, price = row["symbol"], float(row["price"])
        if sym in held:
            continue
        label, _ = news_fn(sym)
        if label == "negative":
            _note(state, now, "Skipped %s: negative news" % sym)
            continue
        qty = math.floor(min(eq * config.RISK_PER_TRADE_PCT / (price * config.STOP_LOSS_PCT),
                             eq * config.MAX_POSITION_PCT / price,
                             state["cash"] / (price * (1 + config.COST_PCT_PER_SIDE))))
        if qty < 1:
            _note(state, now, "Skipped %s: too expensive for the current dummy money" % sym)
            continue
        cost = qty * price * config.COST_PCT_PER_SIDE
        state["cash"] -= qty * price + cost
        state["trades_today"] += 1
        state["positions"].append(dict(
            symbol=sym, qty=qty, entry=price, entry_cost=cost,
            stop=round(price * (1 - config.STOP_LOSS_PCT), 2),
            target=round(price * (1 + config.TARGET_PCT), 2), entry_time=now.isoformat()))
        _log_trade(now, sym, "BUY", qty, price, "Signal: above 20-day avg, volume up, RSI ok", None)
        _note(state, now, "BOUGHT %s x%d at %.2f (news: %s)" % (sym, qty, price, label))


def run_engine(state, signals, prices, intraday, now, news_fn):
    today = now.strftime("%Y-%m-%d")
    if state["day"] != today:
        state["day"] = today
        state["trades_today"] = 0
        state["halted"] = False
        state["day_start_equity"] = equity(state, prices)
    manage_exits(state, intraday, prices, now)
    maybe_enter(state, signals, prices, now, news_fn)
    state["last_run"] = now.isoformat()
    save_state(state)

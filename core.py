"""
Market data, multi-strategy technical indicators, live news sentiment, and paper-trading helpers.
Practice / analysis only. No real orders are ever placed.
"""
import csv
import datetime as dt
from email.utils import parsedate_to_datetime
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
    """Return the current timestamp in IST."""
    return dt.datetime.now(IST)


def market_open(now=None):
    """Return True when NSE cash/F&O regular hours are open (Mon-Fri 09:15-15:30 IST)."""
    now = now or now_ist()
    return now.weekday() < 5 and dt.time(9, 15) <= now.time() <= dt.time(15, 30)


def minutes_since_open(now):
    """Return elapsed minutes since 09:15 IST."""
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
    """Return (list of NSE symbols, source description)."""
    syms = []
    try:
        r = requests.get(FO_URL, headers=UA, timeout=15)
        r.raise_for_status()
        for line in r.text.splitlines():
            parts = [p.strip() for p in line.split(",")]
            if (
                len(parts) > 1
                and re.fullmatch(r"[A-Z0-9&\-]{1,20}", parts[1])
                and parts[1] not in NOT_STOCKS
                and not parts[1].startswith("NIFTY")
            ):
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
        return s, "Saved NSE F&O list (%d stocks)" % len(s)
    s = _read_list(STOCKS_FILE)
    return s, "Backup list from stocks.txt (%d stocks)" % len(s)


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
    """Download NSE prices from Yahoo Finance (about 15 minutes delayed)."""
    result = {}
    symbols = list(symbols)
    for i in range(0, len(symbols), 80):
        chunk = symbols[i:i + 80]
        tickers = [s + ".NS" for s in chunk]
        df = yf.download(
            tickers,
            period=period,
            interval=interval,
            group_by="ticker",
            auto_adjust=True,
            threads=True,
            progress=False,
        )
        result.update(_split(df, chunk))
    return result


# ---------------------------------------------------------------- indicators
def ema(close, span):
    """Compute Exponential Moving Average."""
    return close.ewm(span=span, adjust=False).mean()


def rsi(close, n=14):
    """Compute Wilder's RSI."""
    delta = close.diff()
    up = delta.clip(lower=0)
    down = -delta.clip(upper=0)
    avg_up = up.ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
    avg_down = down.ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
    rs = avg_up / avg_down.replace(0, np.nan)
    out = 100 - 100 / (1 + rs)
    return out.where(avg_down != 0, 100.0)


def macd(close, fast=12, slow=26, signal=9):
    """Compute MACD line, signal line, and histogram."""
    fast_ema = ema(close, fast)
    slow_ema = ema(close, slow)
    macd_line = fast_ema - slow_ema
    signal_line = ema(macd_line, signal)
    hist = macd_line - signal_line
    return macd_line, signal_line, hist


def bollinger_bands(close, period=20, std_mult=2.0):
    """Compute Bollinger Bands (middle, upper, lower)."""
    mid = close.rolling(period).mean()
    std = close.rolling(period).std(ddof=0)
    return mid, mid + std_mult * std, mid - std_mult * std


def true_range(df):
    """Compute Wilder's True Range."""
    prev_close = df["Close"].shift(1)
    tr1 = df["High"] - df["Low"]
    tr2 = (df["High"] - prev_close).abs()
    tr3 = (df["Low"] - prev_close).abs()
    return pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)


def atr(df, period=14):
    """Compute Average True Range using Wilder's smoothing."""
    tr = true_range(df)
    return tr.ewm(alpha=1 / period, adjust=False, min_periods=period).mean()


def adx(df, period=14):
    """Compute ADX, +DI, and -DI."""
    high_diff = df["High"].diff()
    low_diff = -df["Low"].diff()
    plus_dm = high_diff.where((high_diff > low_diff) & (high_diff > 0), 0.0)
    minus_dm = low_diff.where((low_diff > high_diff) & (low_diff > 0), 0.0)
    tr = true_range(df)
    atr_val = tr.ewm(alpha=1 / period, adjust=False, min_periods=period).mean().replace(0, np.nan)
    plus_di = 100 * plus_dm.ewm(alpha=1 / period, adjust=False, min_periods=period).mean() / atr_val
    minus_di = 100 * minus_dm.ewm(alpha=1 / period, adjust=False, min_periods=period).mean() / atr_val
    di_sum = (plus_di + minus_di).replace(0, np.nan)
    dx = 100 * (plus_di - minus_di).abs() / di_sum
    adx_val = dx.ewm(alpha=1 / period, adjust=False, min_periods=period).mean()
    return adx_val, plus_di, minus_di


def supertrend(df, period=10, multiplier=3.0):
    """Compute Supertrend level and direction (+1 bullish, -1 bearish)."""
    hl2 = (df["High"] + df["Low"]) / 2.0
    atr_val = atr(df, period)
    basic_upper = (hl2 + multiplier * atr_val).to_numpy(dtype=float)
    basic_lower = (hl2 - multiplier * atr_val).to_numpy(dtype=float)
    close = df["Close"].to_numpy(dtype=float)

    n = len(df)
    final_upper = np.copy(basic_upper)
    final_lower = np.copy(basic_lower)
    st_line = np.full(n, np.nan, dtype=float)
    st_dir = np.ones(n, dtype=int)

    first_valid = int(np.argmax(~np.isnan(atr_val.to_numpy(dtype=float))))
    if np.isnan(atr_val.iloc[first_valid]):
        return pd.Series(st_line, index=df.index), pd.Series(st_dir, index=df.index)

    for i in range(first_valid + 1, n):
        if np.isnan(basic_upper[i]) or np.isnan(basic_lower[i]):
            continue
        prev_u = final_upper[i - 1]
        prev_l = final_lower[i - 1]
        if not np.isnan(prev_u):
            final_upper[i] = basic_upper[i] if (basic_upper[i] < prev_u or close[i - 1] > prev_u) else prev_u
        if not np.isnan(prev_l):
            final_lower[i] = basic_lower[i] if (basic_lower[i] > prev_l or close[i - 1] < prev_l) else prev_l

        prev_dir = st_dir[i - 1]
        if prev_dir == 1:
            if close[i] < final_lower[i]:
                st_dir[i] = -1
                st_line[i] = final_upper[i]
            else:
                st_dir[i] = 1
                st_line[i] = final_lower[i]
        else:
            if close[i] > final_upper[i]:
                st_dir[i] = 1
                st_line[i] = final_lower[i]
            else:
                st_dir[i] = -1
                st_line[i] = final_upper[i]

    st_line[first_valid] = final_lower[first_valid]
    return pd.Series(st_line, index=df.index), pd.Series(st_dir, index=df.index)


def compute_indicators(df, include_vwap=False):
    """Attach trend, momentum, volatility, volume, and Supertrend indicators to an OHLCV DataFrame."""
    d = df.dropna(subset=["Open", "High", "Low", "Close"]).copy()
    if getattr(d.index, "tz", None) is None:
        d.index = d.index.tz_localize(IST)
    else:
        d.index = d.index.tz_convert(IST)

    d["day"] = d.index.date
    d["ema9"] = ema(d["Close"], config.EMA_FAST)
    d["ema21"] = ema(d["Close"], config.EMA_SLOW)
    d["sma20"] = d["Close"].rolling(config.MA_DAYS).mean()
    d["sma50"] = d["Close"].rolling(config.SMA_TREND).mean()
    d["rsi"] = rsi(d["Close"], config.RSI_DAYS)
    d["macd"], d["macd_signal"], d["macd_hist"] = macd(
        d["Close"], config.MACD_FAST, config.MACD_SLOW, config.MACD_SIGNAL
    )
    d["bb_mid"], d["bb_upper"], d["bb_lower"] = bollinger_bands(
        d["Close"], config.BB_PERIOD, config.BB_STD
    )
    d["atr"] = atr(d, config.ATR_PERIOD)
    d["adx"], d["plus_di"], d["minus_di"] = adx(d, config.ADX_PERIOD)
    d["supertrend"], d["supertrend_dir"] = supertrend(
        d, config.SUPERTREND_PERIOD, config.SUPERTREND_MULT
    )

    if include_vwap:
        tp = (d["High"] + d["Low"] + d["Close"]) / 3.0
        cum_vol = d.groupby("day")["Volume"].cumsum().replace(0, np.nan)
        d["vwap"] = (tp * d["Volume"]).groupby(d["day"]).cumsum() / cum_vol
    else:
        d["vwap"] = np.nan

    return d


def pivot_levels(high, low, close):
    """Compute classic floor pivot, support (S1, S2), and resistance (R1, R2) levels."""
    p = (high + low + close) / 3.0
    r1 = 2 * p - low
    s1 = 2 * p - high
    r2 = p + (high - low)
    s2 = p - (high - low)
    return {
        "pivot": round(float(p), 2),
        "s1": round(float(s1), 2),
        "s2": round(float(s2), 2),
        "r1": round(float(r1), 2),
        "r2": round(float(r2), 2),
    }


def _safe_float(val, default=0.0):
    if val is None or (isinstance(val, float) and (math.isnan(val) or math.isinf(val))):
        return default
    try:
        f = float(val)
        return default if math.isnan(f) or math.isinf(f) else f
    except Exception:
        return default


def _build_check(strategy, passed, reading, guidance, bearish_cond=False):
    state = "Bullish" if passed else ("Bearish" if bearish_cond else "Neutral")
    return {
        "strategy": strategy,
        "status": state,
        "passed": bool(passed),
        "reading": reading,
        "guidance": guidance,
    }


def evaluate_stock(sym, d, mode="swing", now=None):
    """Score a stock across multiple trading strategies and calculate actionable buy/sell levels."""
    now = now or now_ist()
    last = d.iloc[-1]
    price = _safe_float(last["Close"])
    if price <= 0:
        return None

    last_day = d["day"].iloc[-1]
    prev_bars = d[d["day"] < last_day] if mode == "intraday" else d.iloc[:-1]
    prev_close = _safe_float(prev_bars["Close"].iloc[-1], _safe_float(last["Open"], price)) if len(prev_bars) else price
    change_pct = round((price / prev_close - 1.0) * 100.0, 2) if prev_close > 0 else 0.0

    # Relative volume
    if mode == "intraday":
        base_vol = _safe_float(d["Volume"].iloc[-23:-3].mean())
        recent_vol = _safe_float(d["Volume"].iloc[-3:].mean())
        rel_vol = recent_vol / base_vol if base_vol > 0 else np.nan
        today_bars = d[d["day"] == last_day]
        orb_bars = today_bars.iloc[:2]  # first 30 mins (two 15m candles)
        orb_high = _safe_float(orb_bars["High"].max(), price)
        orb_low = _safe_float(orb_bars["Low"].min(), price)
        prev_day_bars = d[d["day"] < last_day]
        if len(prev_day_bars):
            pday = prev_day_bars["day"].iloc[-1]
            p_df = prev_day_bars[prev_day_bars["day"] == pday]
            pivots = pivot_levels(float(p_df["High"].max()), float(p_df["Low"].min()), float(p_df["Close"].iloc[-1]))
        else:
            pivots = pivot_levels(float(today_bars["High"].max()), float(today_bars["Low"].min()), price)
    else:
        live = market_open(now) and last_day == now.date()
        frac = min(1.0, max(0.1, minutes_since_open(now) / 375.0)) if live else 1.0
        avg_vol = _safe_float(d["Volume"].iloc[-(config.MA_DAYS + 1):-1].mean())
        rel_vol = _safe_float(last["Volume"]) / (avg_vol * frac) if avg_vol > 0 else np.nan
        orb_high = _safe_float(d["High"].iloc[-21:-1].max(), price)  # 20-day breakout high
        orb_low = _safe_float(d["Low"].iloc[-21:-1].min(), price)
        ref = d.iloc[-2] if len(d) >= 2 else last
        pivots = pivot_levels(float(ref["High"]), float(ref["Low"]), float(ref["Close"]))

    ema9_v = _safe_float(last["ema9"], price)
    ema21_v = _safe_float(last["ema21"], price)
    sma20_v = _safe_float(last["sma20"], price)
    sma50_v = _safe_float(last["sma50"], ema21_v)
    vwap_v = _safe_float(last["vwap"], price) if mode == "intraday" else np.nan
    rsi_v = _safe_float(last["rsi"], 50.0)
    macd_v = _safe_float(last["macd"], 0.0)
    macd_sig_v = _safe_float(last["macd_signal"], 0.0)
    macd_hist_v = _safe_float(last["macd_hist"], 0.0)
    prev_hist_v = _safe_float(d["macd_hist"].iloc[-2], macd_hist_v) if len(d) >= 2 else macd_hist_v
    atr_v = max(_safe_float(last["atr"], price * 0.015), price * 0.003)
    adx_v = _safe_float(last["adx"], 18.0)
    plus_di_v = _safe_float(last["plus_di"], 20.0)
    minus_di_v = _safe_float(last["minus_di"], 20.0)
    st_val = _safe_float(last["supertrend"], price * 0.98)
    st_dir = int(last["supertrend_dir"]) if not pd.isna(last["supertrend_dir"]) else 1
    bb_upper_v = _safe_float(last["bb_upper"], price * 1.03)
    bb_lower_v = _safe_float(last["bb_lower"], price * 0.97)
    rel_vol_v = _safe_float(rel_vol, 1.0)

    # Evaluate individual trading strategies uniformly
    ema_aligned = price > ema9_v > ema21_v
    above_ma20 = price > sma20_v
    supertrend_bull = st_dir == 1 and price > st_val
    macd_bull = macd_v > macd_sig_v and macd_hist_v >= prev_hist_v
    rsi_momentum = config.RSI_MIN <= rsi_v <= config.RSI_MAX
    rsi_oversold_bounce = rsi_v < 35 and price > ema9_v
    adx_trend_bull = adx_v >= config.ADX_TREND_MIN and plus_di_v > minus_di_v
    vol_surge = rel_vol_v >= 1.1
    bb_healthy = sma20_v < price <= bb_upper_v * 1.005

    checks = []
    if mode == "intraday":
        vwap_bull = price > vwap_v
        orb_breakout = price > orb_high
        checks.append(_build_check(
            "VWAP Control",
            vwap_bull,
            f"Price Rs {price:.2f} vs VWAP Rs {vwap_v:.2f}",
            "Buy only above VWAP; exit if candle closes below VWAP.",
            bearish_cond=price < vwap_v,
        ))
        checks.append(_build_check(
            "Opening Range (ORB)",
            orb_breakout,
            f"ORB High Rs {orb_high:.2f} / Low Rs {orb_low:.2f}",
            "Bullish breakout above first 30-min high; breakdown below ORB low.",
            bearish_cond=price < orb_low,
        ))
    else:
        above_sma50 = price > sma50_v
        breakout_20d = price >= orb_high * 0.995
        checks.append(_build_check(
            "50-DMA Primary Trend",
            above_sma50,
            f"Price Rs {price:.2f} vs 50-DMA Rs {sma50_v:.2f}",
            "Swing/F&O longs work best above the 50-day moving average.",
            bearish_cond=price < sma50_v,
        ))
        checks.append(_build_check(
            "20-Day Breakout / Range",
            breakout_20d or above_ma20,
            f"20D High Rs {orb_high:.2f} / 20-DMA Rs {sma20_v:.2f}",
            "Bullish above 20-DMA or breaking 20-day high; weak below 20-DMA.",
            bearish_cond=price < sma20_v,
        ))

    checks.extend([
        _build_check(
            "EMA 9 / 21 Stack",
            ema_aligned,
            f"EMA9 Rs {ema9_v:.2f} / EMA21 Rs {ema21_v:.2f}",
            "Buy on EMA9 > EMA21 alignment; trail/exit when EMA9 crosses below EMA21.",
            bearish_cond=price < ema21_v and ema9_v < ema21_v,
        ),
        _build_check(
            "Supertrend (10, 3)",
            supertrend_bull,
            f"{'BUY' if st_dir == 1 else 'SELL'} at Rs {st_val:.2f}",
            "Stay long while Supertrend is green; sell immediately if it flips red.",
            bearish_cond=st_dir == -1,
        ),
        _build_check(
            "MACD (12, 26, 9)",
            macd_bull,
            f"MACD {macd_v:.2f} vs Signal {macd_sig_v:.2f}",
            "Bullish momentum when MACD is above signal with rising histogram.",
            bearish_cond=macd_v < macd_sig_v,
        ),
        _build_check(
            "RSI (14) Momentum",
            rsi_momentum or rsi_oversold_bounce,
            f"RSI {rsi_v:.1f} (target {config.RSI_MIN}-{config.RSI_MAX})",
            "Healthy momentum in 50-70 zone; caution/book profits above 75.",
            bearish_cond=rsi_v < 45,
        ),
        _build_check(
            "ADX Trend Strength",
            adx_trend_bull,
            f"ADX {adx_v:.1f} (+DI {plus_di_v:.1f} / -DI {minus_di_v:.1f})",
            "ADX >= 20 with +DI > -DI confirms an active bullish trend.",
            bearish_cond=adx_v >= config.ADX_TREND_MIN and minus_di_v > plus_di_v,
        ),
        _build_check(
            "Volume & Bollinger",
            vol_surge and bb_healthy,
            f"Vol {rel_vol_v:.2f}x · BB Upper Rs {bb_upper_v:.2f}",
            "Needs >1.1x usual volume without being overly stretched past upper band.",
            bearish_cond=rel_vol_v < 0.7 or price < bb_lower_v,
        ),
    ])

    passed_count = sum(1 for c in checks if c["passed"])
    score = round(100.0 * passed_count / len(checks))
    matched = [c["strategy"] for c in checks if c["passed"]]

    # Signal verdict classification
    core_ok = supertrend_bull and (price > vwap_v if mode == "intraday" else above_ma20)
    if score >= 75 and core_ok:
        verdict = "STRONG BUY"
    elif score >= 62 and (supertrend_bull or ema_aligned):
        verdict = "BUY"
    elif score >= 38:
        verdict = "WATCH"
    else:
        verdict = "SELL / AVOID"

    # Compute Buy Zone, Stop Loss, Target 1, Target 2
    if mode == "intraday":
        anchor_support = max(v for v in [vwap_v, ema9_v, ema21_v] if not math.isnan(v) and v < price) if any(
            not math.isnan(v) and v < price for v in [vwap_v, ema9_v, ema21_v]
        ) else price * 0.995
        buy_low = round(max(anchor_support, price * 0.992), 2)
        buy_high = round(price * 1.002, 2)
        atr_sl = price - 1.5 * atr_v
        cand_sl = max(st_val, atr_sl) if (st_dir == 1 and st_val < price) else atr_sl
        min_sl = price * 0.975
        max_sl = price * 0.994
        stop_loss = round(min(max(cand_sl, min_sl), max_sl), 2)
    else:
        below_mas = [v for v in [ema9_v, ema21_v, sma20_v] if not math.isnan(v) and v < price]
        anchor_support = max(below_mas) if below_mas else price * 0.985
        buy_low = round(max(anchor_support, price * 0.98), 2)
        buy_high = round(price * 1.005, 2)
        atr_sl = price - 1.75 * atr_v
        cand_sl = max(st_val, atr_sl) if (st_dir == 1 and st_val < price) else atr_sl
        min_sl = price * 0.92
        max_sl = price * 0.985
        stop_loss = round(min(max(cand_sl, min_sl), max_sl), 2)

    risk = max(price - stop_loss, price * 0.005)
    target_1 = round(max(price + 2.0 * risk, pivots["r1"] if pivots["r1"] > price + risk else price + 2.0 * risk), 2)
    target_2 = round(max(price + 3.0 * risk, pivots["r2"] if pivots["r2"] > target_1 else price + 3.0 * risk), 2)
    risk_reward = round((target_1 - price) / risk, 2) if risk > 0 else 2.0

    sl_pct = round((stop_loss / price - 1.0) * 100.0, 2)
    t1_pct = round((target_1 / price - 1.0) * 100.0, 2)
    t2_pct = round((target_2 / price - 1.0) * 100.0, 2)

    if mode == "intraday":
        exit_triggers = [
            f"Book partial profit at Target 1 (Rs {target_1:.2f}, +{t1_pct:.1f}%), full exit at Target 2 (Rs {target_2:.2f}).",
            f"Hard Stop Loss at Rs {stop_loss:.2f} ({sl_pct:.1f}%) or if Supertrend flips below price.",
            f"Exit early if a 15-min candle closes below VWAP (Rs {vwap_v:.2f}) or EMA 21 (Rs {ema21_v:.2f}).",
            f"Square off all intraday positions by {config.SQUARE_OFF[0]}:{config.SQUARE_OFF[1]:02d} IST.",
        ]
    else:
        exit_triggers = [
            f"Book partial profit at Target 1 (Rs {target_1:.2f}, +{t1_pct:.1f}%), trail remaining to Target 2 (Rs {target_2:.2f}).",
            f"Stop Loss at Rs {stop_loss:.2f} ({sl_pct:.1f}%) or on daily close below Supertrend (Rs {st_val:.2f}).",
            f"Trend exit if daily close drops below 20-DMA (Rs {sma20_v:.2f}) or RSI rises above 78 and reverses.",
            "Before entering F&O lots, verify option/future liquidity, IV, and upcoming expiry/earnings.",
        ]

    summary = {
        "symbol": sym,
        "verdict": verdict,
        "score": int(score),
        "price": round(price, 2),
        "change_pct": change_pct,
        "buy_low": buy_low,
        "buy_high": buy_high,
        "stop_loss": stop_loss,
        "target_1": target_1,
        "target_2": target_2,
        "sl_pct": sl_pct,
        "t1_pct": t1_pct,
        "t2_pct": t2_pct,
        "risk_reward": risk_reward,
        "rsi": round(rsi_v, 1),
        "adx": round(adx_v, 1),
        "rel_volume": round(rel_vol_v, 2),
        "supertrend": "BULL" if st_dir == 1 else "BEAR",
        "supertrend_level": round(st_val, 2),
        "macd_state": "Bullish" if macd_bull else ("Above Sig" if macd_v > macd_sig_v else "Bearish"),
        "vwap": round(vwap_v, 2) if not math.isnan(vwap_v) else None,
        "ema9": round(ema9_v, 2),
        "ema21": round(ema21_v, 2),
        "sma20": round(sma20_v, 2),
        "sma50": round(sma50_v, 2),
        "atr": round(atr_v, 2),
        "strategies": matched,
        "strategy_count": passed_count,
        "trend": [round(float(x), 2) for x in d["Close"].tail(20).tolist()],
        "data_date": str(last_day),
    }

    detail = {
        "summary": summary,
        "checks": checks,
        "pivots": pivots,
        "exit_triggers": exit_triggers,
        "orb_high": round(orb_high, 2),
        "orb_low": round(orb_low, 2),
    }
    return summary, detail


def analyze_intraday(raw, now=None):
    """Run multi-strategy intraday (15m) analysis over downloaded OHLCV frames."""
    now = now or now_ist()
    rows, frames, details = [], {}, {}
    for sym, df in raw.items():
        if len(df) < 35:
            continue
        d = compute_indicators(df, include_vwap=True)
        if len(d) < 30:
            continue
        res = evaluate_stock(sym, d, mode="intraday", now=now)
        if not res:
            continue
        summary, detail = res
        rows.append(summary)
        details[sym] = detail
        frames[sym] = d.tail(75)

    out = pd.DataFrame(rows)
    if not out.empty:
        out = out.sort_values(["score", "rel_volume"], ascending=[False, False]).reset_index(drop=True)
    return out, frames, details


def analyze_swing(daily, now=None):
    """Run multi-strategy F&O / swing (daily) analysis over downloaded OHLCV frames."""
    now = now or now_ist()
    rows, frames, details = [], {}, {}
    for sym, df in daily.items():
        if len(df) < 55:
            continue
        d = compute_indicators(df, include_vwap=False)
        if len(d) < 50:
            continue
        res = evaluate_stock(sym, d, mode="swing", now=now)
        if not res:
            continue
        summary, detail = res
        rows.append(summary)
        details[sym] = detail
        frames[sym] = d.tail(90)

    out = pd.DataFrame(rows)
    if not out.empty:
        out = out.sort_values(["score", "rel_volume"], ascending=[False, False]).reset_index(drop=True)
    return out, frames, details


def scan(daily, now=None):
    """Legacy single-rule scanner kept for compatibility with backtest.py / scripts."""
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


# ---------------------------------------------------------------- live news
POSITIVE = set("""surge surges rally rallies gain gains jumps jump record profit profits upgrade upgraded beats
wins win order orders growth strong rises rise soars bullish dividend expansion boost approval breakout highs""".split())
NEGATIVE = set("""fraud probe raid lawsuit loss losses falls fall plunge plunges slump downgrade downgraded penalty
fine default crash scam ban resigns selloff weak decline declines drops drop tumbles sinks concern warning
layoffs cut cuts slashes investigation breakdown""".split())


def _score_headline(title):
    words = re.findall(r"[a-z]+", title.lower())
    pos = [w for w in words if w in POSITIVE]
    neg = [w for w in words if w in NEGATIVE]
    score = len(pos) - len(neg)
    label = "positive" if score > 0 else "negative" if score < 0 else "neutral"
    return label, score, pos, neg


def _format_pubdate(raw_date):
    if not raw_date:
        return ""
    try:
        parsed = parsedate_to_datetime(raw_date)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=dt.timezone.utc)
        return parsed.astimezone(IST).strftime("%d %b, %H:%M IST")
    except Exception:
        return raw_date[:16]


def news_details(query, max_items=10):
    """Fetch live Google News RSS items and score sentiment for a stock or market query."""
    url = "https://news.google.com/rss/search?q=%s&hl=en-IN&gl=IN&ceid=IN:en" % quote(query)
    try:
        r = requests.get(url, headers=UA, timeout=10)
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
        source_el = item.find("source")
        source = source_el.text.strip() if source_el is not None and source_el.text else "Google News"
        label, sc, pos_hits, neg_hits = _score_headline(title)
        total_score += sc
        articles.append({
            "title": title,
            "link": link,
            "source": source,
            "published": _format_pubdate(pub_raw),
            "sentiment": label,
            "pos_hits": pos_hits,
            "neg_hits": neg_hits,
        })

    overall = "positive" if total_score > 0 else "negative" if total_score < 0 else "neutral"
    return overall, total_score, articles


def news_sentiment(symbol):
    """Return (overall_label, headline_titles) for a stock symbol."""
    label, _, articles = news_details(symbol + " share NSE", max_items=8)
    return label, [a["title"] for a in articles]


# ---------------------------------------------------------------- dummy-money account (CLI / optional)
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
                if bar["Low"] <= pos["stop"]:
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

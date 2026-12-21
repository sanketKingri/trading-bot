"""
Multi-strategy technical indicators, chart pattern detection, and trade level engine.
PRACTICE / LEARNING ONLY. Not investment advice.
Each of 12 strategies votes +1 (bullish), 0 (neutral), or -1 (bearish).
"""
import numpy as np
import pandas as pd


def ema(s: pd.Series, n: int) -> pd.Series:
    return s.ewm(span=n, adjust=False).mean()


def rsi(s: pd.Series, n: int = 14) -> pd.Series:
    d = s.diff()
    up, dn = d.clip(lower=0), -d.clip(upper=0)
    ru = up.ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
    rd = dn.ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
    rs = ru / rd.replace(0, np.nan)
    out = 100 - 100 / (1 + rs)
    return out.where(rd != 0, 100.0)


def stoch_rsi(s: pd.Series, n: int = 14, k_smooth: int = 3, d_smooth: int = 3):
    """Stochastic RSI (%K and %D on 0-100 scale) for early momentum turns."""
    r = rsi(s, n)
    lo = r.rolling(n, min_periods=n).min()
    hi = r.rolling(n, min_periods=n).max()
    denom = (hi - lo).replace(0, np.nan)
    raw = 100.0 * (r - lo) / denom
    k = raw.rolling(k_smooth, min_periods=1).mean()
    d = k.rolling(d_smooth, min_periods=1).mean()
    return k, d


def true_range(df: pd.DataFrame) -> pd.Series:
    pc = df["Close"].shift(1)
    return pd.concat(
        [df["High"] - df["Low"], (df["High"] - pc).abs(), (df["Low"] - pc).abs()],
        axis=1,
    ).max(axis=1)


def atr(df: pd.DataFrame, n: int = 14) -> pd.Series:
    tr = true_range(df)
    return tr.ewm(alpha=1 / n, adjust=False, min_periods=n).mean()


def adx(df: pd.DataFrame, n: int = 14):
    up, dn = df["High"].diff(), -df["Low"].diff()
    plus = pd.Series(np.where((up > dn) & (up > 0), up, 0.0), index=df.index)
    minus = pd.Series(np.where((dn > up) & (dn > 0), dn, 0.0), index=df.index)
    a = atr(df, n).replace(0, np.nan)
    pdi = 100 * plus.ewm(alpha=1 / n, adjust=False, min_periods=n).mean() / a
    mdi = 100 * minus.ewm(alpha=1 / n, adjust=False, min_periods=n).mean() / a
    dx = 100 * (pdi - mdi).abs() / (pdi + mdi).replace(0, np.nan)
    return dx.ewm(alpha=1 / n, adjust=False, min_periods=n).mean(), pdi, mdi


def supertrend(df: pd.DataFrame, n: int = 10, mult: float = 3.0):
    """Return (supertrend_line, supertrend_direction) with NaN-safe initialization."""
    hl2 = (df["High"] + df["Low"]) / 2.0
    a = atr(df, n)
    ub = (hl2 + mult * a).to_numpy(dtype=float)
    lb = (hl2 - mult * a).to_numpy(dtype=float)
    close = df["Close"].to_numpy(dtype=float)

    length = len(df)
    st_line = np.full(length, np.nan, dtype=float)
    st_dir = np.ones(length, dtype=int)

    valid_idx = np.where(np.isfinite(ub) & np.isfinite(lb) & np.isfinite(close))[0]
    if len(valid_idx) == 0:
        return pd.Series(st_line, index=df.index), pd.Series(st_dir, index=df.index)

    start = int(valid_idx[0])
    fub = ub[start]
    flb = lb[start]
    direction = 1
    st_line[start] = flb

    for i in range(start + 1, length):
        if not (np.isfinite(ub[i]) and np.isfinite(lb[i]) and np.isfinite(close[i])):
            st_dir[i] = direction
            st_line[i] = st_line[i - 1]
            continue
        fub = ub[i] if (ub[i] < fub or close[i - 1] > fub) else fub
        flb = lb[i] if (lb[i] > flb or close[i - 1] < flb) else flb
        if direction == 1 and close[i] < flb:
            direction = -1
        elif direction == -1 and close[i] > fub:
            direction = 1
        st_dir[i] = direction
        st_line[i] = flb if direction == 1 else fub

    return pd.Series(st_line, index=df.index), pd.Series(st_dir, index=df.index)


def ichimoku(df: pd.DataFrame):
    """Return Tenkan (9), Kijun (26), Senkou A, and Senkou B (non-shifted current cloud)."""
    tenkan = (df["High"].rolling(9, min_periods=9).max() + df["Low"].rolling(9, min_periods=9).min()) / 2.0
    kijun = (df["High"].rolling(26, min_periods=26).max() + df["Low"].rolling(26, min_periods=26).min()) / 2.0
    span_a = ((tenkan + kijun) / 2.0).shift(26)
    span_b = ((df["High"].rolling(52, min_periods=26).max() + df["Low"].rolling(52, min_periods=26).min()) / 2.0).shift(26)
    return tenkan, kijun, span_a, span_b


def obv(close: pd.Series, volume: pd.Series) -> pd.Series:
    """On-Balance Volume."""
    sign = np.sign(close.diff().fillna(0.0))
    return (sign * volume.fillna(0.0)).cumsum()


def pivot_levels(high: float, low: float, close: float) -> dict:
    """Classic floor pivot, support (S1, S2), and resistance (R1, R2)."""
    p = (high + low + close) / 3.0
    return {
        "pivot": round(float(p), 2),
        "s1": round(float(2 * p - high), 2),
        "s2": round(float(p - (high - low)), 2),
        "r1": round(float(2 * p - low), 2),
        "r2": round(float(p + (high - low)), 2),
    }


def _f(x, default=None):
    try:
        v = float(x)
        return v if np.isfinite(v) else default
    except Exception:
        return default


def _pivots(arr, kind, k=3):
    out = []
    for i in range(k, len(arr) - k):
        seg = arr[i - k:i + k + 1]
        if (kind == "min" and arr[i] == seg.min()) or (kind == "max" and arr[i] == seg.max()):
            out.append(i)
    return out


def detect_pattern(d: pd.DataFrame, adx_value=None):
    """Identify chart patterns in plain language: (name, explanation, mood)."""
    o, h, l, c = (d[x].values.astype(float) for x in ("Open", "High", "Low", "Close"))
    n = len(c)
    if n < 30:
        return None
    price = c[-1]
    if price > np.nanmax(h[-21:-1]):
        return ("Breakout", "Price jumped above its 20-bar high. Buyers are taking control.", 1)
    if price < np.nanmin(l[-21:-1]):
        return ("Breakdown", "Price dropped below its 20-bar low. Sellers are taking control.", -1)

    w = min(40, n)
    lw, hw = l[-w:], h[-w:]
    mins, maxs = _pivots(lw, "min"), _pivots(hw, "max")
    if len(mins) >= 2:
        i1, i2 = mins[-2], mins[-1]
        peak = hw[i1:i2 + 1].max()
        if (
            i2 - i1 >= 6
            and i2 >= w - 18
            and lw[i2] > 0
            and abs(lw[i1] - lw[i2]) / lw[i2] <= 0.012
            and peak > lw[i2] * 1.015
            and price > lw[i2] * 1.008
        ):
            return ("Double bottom", "Price bounced twice from the same support zone — bullish reversal sign.", 1)
    if len(maxs) >= 2:
        i1, i2 = maxs[-2], maxs[-1]
        dip = lw[i1:i2 + 1].min()
        if (
            i2 - i1 >= 6
            and i2 >= w - 18
            and hw[i2] > 0
            and abs(hw[i1] - hw[i2]) / hw[i2] <= 0.012
            and dip < hw[i2] * 0.985
            and price < hw[i2] * 0.992
        ):
            return ("Double top", "Price rejected twice near the same resistance — bearish reversal sign.", -1)

    if c[-2] < o[-2] and c[-1] > o[-1] and o[-1] <= c[-2] and c[-1] >= o[-2]:
        return ("Bullish engulfing", "Latest green candle fully engulfed the prior red candle.", 1)
    if c[-2] > o[-2] and c[-1] < o[-1] and o[-1] >= c[-2] and c[-1] <= o[-2]:
        return ("Bearish engulfing", "Latest red candle fully engulfed the prior green candle.", -1)

    a_, b_ = slice(-10, -5), slice(-5, None)
    if l[b_].min() > l[a_].min() and h[b_].max() > h[a_].max():
        return ("Higher highs & lows", "Price is climbing in a clean stair-step uptrend.", 1)
    if l[b_].min() < l[a_].min() and h[b_].max() < h[a_].max():
        return ("Lower highs & lows", "Price is falling in a clean stair-step downtrend.", -1)

    if adx_value is not None and adx_value < 20:
        return ("Sideways range", "ADX is below 20 — choppy market, higher false-signal risk.", 0)
    return None


def analyze(df: pd.DataFrame, intraday: bool = False, day_fraction: float = 1.0):
    """Run 12-strategy analysis on OHLCV data. Returns rich dict or None if insufficient data."""
    d = df.dropna(subset=["Open", "High", "Low", "Close"]).copy()
    d = d[~d.index.duplicated(keep="last")].sort_index()
    if len(d) < 40:
        return None

    c, v = d["Close"], d["Volume"].fillna(0.0)
    d["ema9"] = ema(c, 9)
    d["ema21"] = ema(c, 21)
    d["ema50"] = ema(c, 50)
    d["sma20"] = c.rolling(20).mean()
    d["macd"] = ema(c, 12) - ema(c, 26)
    d["macd_sig"] = ema(d["macd"], 9)
    d["hist"] = d["macd"] - d["macd_sig"]
    d["rsi"] = rsi(c, 14)
    d["srsi_k"], d["srsi_d"] = stoch_rsi(c, 14, 3, 3)

    mid, sd = d["sma20"], c.rolling(20).std(ddof=0)
    d["bb_mid"], d["bb_up"], d["bb_lo"] = mid, mid + 2.0 * sd, mid - 2.0 * sd
    d["atr"] = atr(d, 14)
    d["adx"], d["pdi"], d["mdi"] = adx(d, 14)
    d["st_line"], d["st"] = supertrend(d, 10, 3.0)
    d["tenkan"], d["kijun"], d["span_a"], d["span_b"] = ichimoku(d)
    d["obv"] = obv(c, v)
    d["obv_ema"] = ema(d["obv"], 10)

    if intraday:
        day = pd.Series(d.index.date, index=d.index)
        tp = (d["High"] + d["Low"] + c) / 3.0
        cumv = v.groupby(day).cumsum().replace(0, np.nan)
        d["vwap"] = (tp * v).groupby(day).cumsum() / cumv
    else:
        d["vwap"] = np.nan

    last, prev = d.iloc[-1], d.iloc[-2]
    price = _f(last["Close"])
    if not price or price <= 0:
        return None

    # Relative volume
    if intraday:
        base = _f(v.iloc[-23:-3].mean(), 0.0)
        recent = _f(v.iloc[-3:].mean(), 0.0)
        k = 3
        days = np.array(d.index.date)
        before = d[days < days[-1]]
        today_df = d[days == days[-1]]
        ref = before if len(before) else d.iloc[:-1]
        prev_close = _f(ref["Close"].iloc[-1], _f(today_df["Open"].iloc[0], price))
        orb_bars = today_df.iloc[:2]
        orb_hi = _f(orb_bars["High"].max(), price)
        orb_lo = _f(orb_bars["Low"].min(), price)
        if len(before):
            pday = before[before.index.date == before.index.date[-1]]
            pivots = pivot_levels(float(pday["High"].max()), float(pday["Low"].min()), float(pday["Close"].iloc[-1]))
        else:
            pivots = pivot_levels(float(today_df["High"].max()), float(today_df["Low"].min()), price)
    else:
        base = _f(v.iloc[-21:-1].mean(), 0.0)
        recent = _f(last["Volume"], 0.0) / max(day_fraction, 0.1)
        k = 1
        prev_close = _f(prev["Close"], price)
        orb_hi = _f(d["High"].iloc[-21:-1].max(), price)
        orb_lo = _f(d["Low"].iloc[-21:-1].min(), price)
        pivots = pivot_levels(float(prev["High"]), float(prev["Low"]), float(prev["Close"]))

    rel_vol = (recent / base) if (base and base > 0) else 1.0

    votes, cautions = [], []

    def vote(name: str, val: int, reading: str, text: str):
        votes.append({"strategy": name, "vote": int(val), "reading": reading, "reason": text})

    # 1. Triple EMA Trend Stack
    e9, e21, e50 = _f(last["ema9"], price), _f(last["ema21"], price), _f(last["ema50"], price)
    if price > e9 > e21 and e21 >= e50 * 0.998:
        vote("EMA Stack (9/21/50)", 1, f"9:{e9:.1f} > 21:{e21:.1f}", "Short & medium EMAs aligned bullishly")
    elif price < e9 < e21 and e21 <= e50 * 1.002:
        vote("EMA Stack (9/21/50)", -1, f"9:{e9:.1f} < 21:{e21:.1f}", "Short & medium EMAs aligned bearishly")
    else:
        vote("EMA Stack (9/21/50)", 0, f"9:{e9:.1f} / 21:{e21:.1f}", "EMAs are tangled / no clean alignment")

    # 2. Anchor Level: VWAP (Intraday) or 50-EMA (Daily)
    if intraday:
        anchor = _f(last["vwap"])
        anchor_name = "VWAP"
    else:
        anchor = e50
        anchor_name = "50-EMA"
    if anchor is None:
        vote(f"{anchor_name} Control", 0, "N/A", "Anchor level unavailable")
    elif price > anchor:
        vote(f"{anchor_name} Control", 1, f"Above Rs {anchor:.2f}", f"Buyers control price above {anchor_name}")
    else:
        vote(f"{anchor_name} Control", -1, f"Below Rs {anchor:.2f}", f"Sellers control price below {anchor_name}")

    # 3. Supertrend (10, 3)
    st_dir = int(_f(last["st"], 1))
    st_val = _f(last["st_line"], price * 0.98)
    if st_dir > 0:
        vote("Supertrend (10, 3)", 1, f"UP · SL Rs {st_val:.2f}", "Supertrend is green (support below price)")
    else:
        vote("Supertrend (10, 3)", -1, f"DOWN · SL Rs {st_val:.2f}", "Supertrend is red (resistance above price)")

    # 4. MACD (12, 26, 9)
    hn, hp = _f(last["hist"], 0.0), _f(prev["hist"], 0.0)
    mc, ms = _f(last["macd"], 0.0), _f(last["macd_sig"], 0.0)
    if mc > ms and hn >= hp:
        vote("MACD (12, 26, 9)", 1, f"Hist {hn:+.2f}", "MACD above signal with expanding bullish push")
    elif mc < ms and hn <= hp:
        vote("MACD (12, 26, 9)", -1, f"Hist {hn:+.2f}", "MACD below signal with expanding bearish push")
    else:
        vote("MACD (12, 26, 9)", 0, f"Hist {hn:+.2f}", "MACD momentum is mixed / fading")

    # 5. RSI (14)
    r = _f(last["rsi"])
    if r is None:
        vote("RSI (14)", 0, "N/A", "Insufficient bars")
    elif r > 72:
        vote("RSI (14)", 0, f"{r:.1f} (Overbought)", "Overheated; wait for pullback")
        cautions.append(f"RSI is {r:.1f} (overbought) — pullback risk if chasing")
    elif r >= 50:
        vote("RSI (14)", 1, f"{r:.1f} (Bullish)", "Healthy bullish zone (50-72)")
    elif r >= 30:
        vote("RSI (14)", -1, f"{r:.1f} (Bearish)", "Bearish momentum zone (30-50)")
    else:
        vote("RSI (14)", 0, f"{r:.1f} (Oversold)", "Oversold; bounce risk")
        cautions.append(f"RSI is {r:.1f} (oversold) — sharp bounce possible")

    # 6. Stochastic RSI (14, 3, 3)
    sk, sd_v = _f(last["srsi_k"]), _f(last["srsi_d"])
    if sk is None or sd_v is None:
        vote("StochRSI (14, 3, 3)", 0, "N/A", "Insufficient bars")
    elif sk > sd_v and sk < 85:
        vote("StochRSI (14, 3, 3)", 1, f"%K {sk:.0f} > %D {sd_v:.0f}", "Fast momentum turning upward")
    elif sk < sd_v and sk > 15:
        vote("StochRSI (14, 3, 3)", -1, f"%K {sk:.0f} < %D {sd_v:.0f}", "Fast momentum turning downward")
    else:
        vote("StochRSI (14, 3, 3)", 0, f"%K {sk:.0f} / %D {sd_v:.0f}", "At extreme; wait for cross")

    # 7. ADX (14) Trend Strength
    adx_v = _f(last["adx"], 15.0)
    pdi, mdi = _f(last["pdi"], 20.0), _f(last["mdi"], 20.0)
    if adx_v < 20:
        vote("ADX Trend Strength", 0, f"ADX {adx_v:.1f} (Weak)", "Sideways chop (<20); avoid option buying")
        cautions.append(f"ADX is {adx_v:.1f} (<20) — sideways market, watch for false signals")
    elif pdi > mdi:
        vote("ADX Trend Strength", 1, f"ADX {adx_v:.1f} (+DI>{mdi:.0f})", "Strong trend led by buyers")
    else:
        vote("ADX Trend Strength", -1, f"ADX {adx_v:.1f} (-DI>{pdi:.0f})", "Strong trend led by sellers")

    # 8. Ichimoku Cloud Bias
    tk, kj = _f(last["tenkan"]), _f(last["kijun"])
    sa, sb = _f(last["span_a"]), _f(last["span_b"])
    if None not in (tk, kj, sa, sb):
        cloud_top, cloud_bot = max(sa, sb), min(sa, sb)
        if price > cloud_top and tk >= kj:
            vote("Ichimoku Cloud", 1, "Above Cloud · TK Bull", "Price above cloud with bullish Tenkan/Kijun")
        elif price < cloud_bot and tk <= kj:
            vote("Ichimoku Cloud", -1, "Below Cloud · TK Bear", "Price below cloud with bearish Tenkan/Kijun")
        else:
            vote("Ichimoku Cloud", 0, "Inside / Mixed Cloud", "Price inside cloud / consolidation")
    else:
        vote("Ichimoku Cloud", 0, "Building", "Need more bars for full cloud")

    # 9. OBV Money Flow
    obv_v, obv_e = _f(last["obv"]), _f(last["obv_ema"])
    if obv_v is not None and obv_e is not None:
        if obv_v > obv_e:
            vote("OBV Money Flow", 1, "Accumulation", "On-Balance Volume above its 10-EMA (buying flow)")
        elif obv_v < obv_e:
            vote("OBV Money Flow", -1, "Distribution", "On-Balance Volume below its 10-EMA (selling flow)")
        else:
            vote("OBV Money Flow", 0, "Flat", "Neutral volume flow")
    else:
        vote("OBV Money Flow", 0, "Flat", "No volume flow data")

    # 10. Bollinger Bands (20, 2.0)
    lo_b, up_b = _f(last["bb_lo"]), _f(last["bb_up"])
    if lo_b is None or up_b is None or up_b <= lo_b:
        vote("Bollinger Bands", 0, "N/A", "Insufficient bars")
    else:
        pb = (price - lo_b) / (up_b - lo_b)
        if pb > 1.0:
            vote("Bollinger Bands", 0, "Above Upper Band", "Extended above upper band")
            cautions.append("Price stretched above upper Bollinger Band")
        elif pb < 0.0:
            vote("Bollinger Bands", 0, "Below Lower Band", "Extended below lower band")
            cautions.append("Price stretched below lower Bollinger Band")
        elif pb >= 0.52:
            vote("Bollinger Bands", 1, f"Upper half ({pb*100:.0f}%)", "Trading cleanly in upper Bollinger zone")
        elif pb <= 0.48:
            vote("Bollinger Bands", -1, f"Lower half ({pb*100:.0f}%)", "Trading in lower Bollinger zone")
        else:
            vote("Bollinger Bands", 0, "At Midline", "Sitting right on 20-SMA midline")

    # 11. Breakout / ORB
    if intraday:
        if price > orb_hi:
            vote("ORB / Range Breakout", 1, f"Above ORB Rs {orb_hi:.2f}", "Broke above opening 30-min range high")
        elif price < orb_lo:
            vote("ORB / Range Breakout", -1, f"Below ORB Rs {orb_lo:.2f}", "Broke below opening 30-min range low")
        else:
            vote("ORB / Range Breakout", 0, f"Inside {orb_lo:.1f}-{orb_hi:.1f}", "Still inside opening range")
    else:
        if price > orb_hi:
            vote("20-Bar Breakout", 1, f"Above 20D Rs {orb_hi:.2f}", "Fresh 20-day high breakout")
        elif price < orb_lo:
            vote("20-Bar Breakout", -1, f"Below 20D Rs {orb_lo:.2f}", "Fresh 20-day low breakdown")
        else:
            vote("20-Bar Breakout", 0, f"Range {orb_lo:.1f}-{orb_hi:.1f}", "Consolidating inside 20-day range")

    # 12. Volume + Candle Confirmation
    move = price - _f(d["Close"].iloc[-1 - k], price)
    bar_rng = max(_f(last["High"], price) - _f(last["Low"], price), 1e-6)
    close_pos = (price - _f(last["Low"], price)) / bar_rng
    if rel_vol >= 1.15 and move > 0 and close_pos >= 0.55:
        vote("Volume & Candle", 1, f"{rel_vol:.2f}x Vol · Strong close", "High-volume buying with strong candle body")
    elif rel_vol >= 1.15 and move < 0 and close_pos <= 0.45:
        vote("Volume & Candle", -1, f"{rel_vol:.2f}x Vol · Weak close", "High-volume selling pressure")
    else:
        vote("Volume & Candle", 0, f"{rel_vol:.2f}x Vol", "Normal volume / indecisive candle close")

    score = sum(x["vote"] for x in votes)
    n = len(votes)
    bull_count = sum(1 for x in votes if x["vote"] == 1)
    bear_count = sum(1 for x in votes if x["vote"] == -1)
    confidence_pct = round(100.0 * abs(score) / n)

    if score >= 7 and adx_v >= 18:
        verdict, side = "STRONG BUY", "BUY"
    elif score >= 4:
        verdict, side = "BUY", "BUY"
    elif score <= -7 and adx_v >= 18:
        verdict, side = "STRONG SELL", "SELL"
    elif score <= -4:
        verdict, side = "SELL", "SELL"
    else:
        verdict, side = "WAIT", "WAIT"

    # ATR + Supertrend anchored Entry Zone, Stop Loss, Target 1, Target 2
    atr_v = max(_f(last["atr"], price * 0.012), price * 0.0025)
    sl_mult = 1.6 if intraday else 1.8
    dist = max(sl_mult * atr_v, 0.004 * price)
    if side == "SELL":
        entry_low = round(price * 0.998, 2)
        entry_high = round(min(max(e9, price), price * 1.006), 2)
        cand_sl = price + dist
        if st_dir < 0 and st_val > price and (st_val - price) <= 2.5 * dist:
            cand_sl = max(st_val, price + 0.8 * dist)
        stop = round(cand_sl, 2)
        risk = max(stop - price, price * 0.004)
        target_1 = round(price - 1.8 * risk, 2)
        target_2 = round(price - 3.0 * risk, 2)
    else:
        anchor_pull = max([x for x in [anchor, e9, e21] if x is not None and x < price], default=price * 0.994)
        entry_low = round(max(anchor_pull, price * 0.99), 2)
        entry_high = round(price * 1.002, 2)
        cand_sl = price - dist
        if st_dir > 0 and st_val < price and (price - st_val) <= 2.5 * dist:
            cand_sl = min(st_val, price - 0.8 * dist)
        stop = round(max(cand_sl, price * 0.85), 2)
        risk = max(price - stop, price * 0.004)
        target_1 = round(price + 1.8 * risk, 2)
        target_2 = round(price + 3.0 * risk, 2)

    rr = round(abs(target_1 - price) / max(abs(price - stop), 1e-6), 2)
    chg = round((price / prev_close - 1.0) * 100.0, 2) if prev_close > 0 else 0.0
    chart = d[d.index.date == d.index.date[-1]].copy() if intraday else d.tail(75).copy()
    pattern = detect_pattern(d, adx_v)

    return {
        "price": round(price, 2),
        "change_pct": chg,
        "score": score,
        "n": n,
        "bull_count": bull_count,
        "bear_count": bear_count,
        "confidence_pct": confidence_pct,
        "verdict": verdict,
        "side": side,
        "entry_low": entry_low,
        "entry_high": entry_high,
        "stop": stop,
        "target": target_1,
        "target2": target_2,
        "risk_reward": rr,
        "rsi": round(r, 1) if r is not None else 50.0,
        "adx": round(adx_v, 1),
        "rel_vol": round(rel_vol, 2),
        "atr": round(atr_v, 2),
        "supertrend": "UP" if st_dir > 0 else "DOWN",
        "pivots": pivots,
        "votes": votes,
        "cautions": cautions,
        "pattern": pattern,
        "is_intraday": intraday,
        "trend": [round(float(x), 2) for x in d["Close"].tail(20).tolist()],
        "chart": chart,
    }

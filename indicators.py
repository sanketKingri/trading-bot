"""
Indicators and the multi-strategy score. PRACTICE / LEARNING ONLY.
Each strategy gives a vote: +1 (bullish), 0 (neutral), -1 (bearish).
Total score decides: STRONG BUY / BUY / WAIT / SELL / STRONG SELL.
"""
import numpy as np
import pandas as pd


def ema(s, n):
    return s.ewm(span=n, adjust=False).mean()


def rsi(s, n=14):
    d = s.diff()
    up, dn = d.clip(lower=0), -d.clip(upper=0)
    ru = up.ewm(alpha=1 / n, adjust=False).mean()
    rd = dn.ewm(alpha=1 / n, adjust=False).mean()
    return 100 - 100 / (1 + ru / rd.replace(0, np.nan))


def atr(df, n=14):
    pc = df["Close"].shift()
    tr = pd.concat([df["High"] - df["Low"], (df["High"] - pc).abs(), (df["Low"] - pc).abs()], axis=1).max(axis=1)
    return tr.ewm(alpha=1 / n, adjust=False).mean()


def adx(df, n=14):
    up, dn = df["High"].diff(), -df["Low"].diff()
    plus = pd.Series(np.where((up > dn) & (up > 0), up, 0.0), index=df.index)
    minus = pd.Series(np.where((dn > up) & (dn > 0), dn, 0.0), index=df.index)
    a = atr(df, n).replace(0, np.nan)
    pdi = 100 * plus.ewm(alpha=1 / n, adjust=False).mean() / a
    mdi = 100 * minus.ewm(alpha=1 / n, adjust=False).mean() / a
    dx = 100 * (pdi - mdi).abs() / (pdi + mdi).replace(0, np.nan)
    return dx.ewm(alpha=1 / n, adjust=False).mean(), pdi, mdi


def supertrend(df, n=10, mult=3.0):
    """Returns +1 (uptrend) or -1 (downtrend) for every bar."""
    hl2 = (df["High"] + df["Low"]) / 2
    a = atr(df, n)
    ub, lb = (hl2 + mult * a).values, (hl2 - mult * a).values
    close = df["Close"].values
    out = np.ones(len(df))
    fub, flb, direction = ub[0], lb[0], 1
    for i in range(1, len(df)):
        fub_new = ub[i] if (ub[i] < fub or close[i - 1] > fub) else fub
        flb_new = lb[i] if (lb[i] > flb or close[i - 1] < flb) else flb
        fub, flb = fub_new, flb_new
        if direction == 1 and close[i] < flb:
            direction = -1
        elif direction == -1 and close[i] > fub:
            direction = 1
        out[i] = direction
    return pd.Series(out, index=df.index)


def _f(x):
    try:
        x = float(x)
        return x if np.isfinite(x) else None
    except Exception:
        return None


def analyze(df, intraday=False, day_fraction=1.0):
    """Run every strategy on one stock. Returns a dict, or None if there is not enough data."""
    d = df.dropna(subset=["Close"]).copy()
    d = d[~d.index.duplicated()]
    if len(d) < 40:
        return None
    c, v = d["Close"], d["Volume"]
    d["ema9"], d["ema21"], d["ema50"] = ema(c, 9), ema(c, 21), ema(c, 50)
    macd = ema(c, 12) - ema(c, 26)
    d["hist"] = macd - ema(macd, 9)
    d["rsi"] = rsi(c, 14)
    mid, sd = c.rolling(20).mean(), c.rolling(20).std()
    d["bb_mid"], d["bb_up"], d["bb_lo"] = mid, mid + 2 * sd, mid - 2 * sd
    d["atr"] = atr(d, 14)
    d["adx"], d["pdi"], d["mdi"] = adx(d, 14)
    d["st"] = supertrend(d, 10, 3.0)
    if intraday:
        day = pd.Series(d.index.date, index=d.index)
        tp = (d["High"] + d["Low"] + c) / 3
        cumv = v.groupby(day).cumsum().replace(0, np.nan)
        d["vwap"] = (tp * v).groupby(day).cumsum() / cumv
    last, prev = d.iloc[-1], d.iloc[-2]
    price = float(last["Close"])

    # ---- volume compared with usual
    if intraday:
        base, recent, k = v.iloc[-23:-3].mean(), v.iloc[-3:].mean(), 3
    else:
        base, recent, k = v.iloc[-21:-1].mean(), v.iloc[-1] / max(day_fraction, 0.1), 1
    rel = float(recent / base) if base and base > 0 else float("nan")

    # ---- previous day / bar levels
    if intraday:
        days = np.array(d.index.date)
        before = d[days < days[-1]]
        ref = before if len(before) else d.iloc[:-1]
    else:
        ref = d.iloc[:-1]

    votes, cautions = [], []

    def vote(name, val, text):
        votes.append((name, int(val), text))

    # 1 Trend
    e9, e21 = _f(last["ema9"]), _f(last["ema21"])
    if e9 > e21 and price > e21:
        vote("Trend", 1, "Price is climbing steadily")
    elif e9 < e21 and price < e21:
        vote("Trend", -1, "Price is falling steadily")
    else:
        vote("Trend", 0, "No steady direction yet")

    # 2 Level
    if intraday:
        ref_v, nm = _f(last["vwap"]), "today's average price"
    else:
        ref_v, nm = _f(last["ema50"]), "its 2-month average price"
    if ref_v is None:
        vote("Level", 0, "Not enough data yet")
    elif price > ref_v:
        vote("Level", 1, "Price is above " + nm)
    else:
        vote("Level", -1, "Price is below " + nm)

    # 3 MACD
    hn, hp = _f(last["hist"]), _f(prev["hist"])
    if hn > 0 and hn >= hp:
        vote("MACD", 1, "The buying push is getting stronger")
    elif hn < 0 and hn <= hp:
        vote("MACD", -1, "The selling push is getting stronger")
    else:
        vote("MACD", 0, "The push is fading")

    # 4 RSI
    r = _f(last["rsi"])
    if r is None:
        vote("RSI", 0, "")
    elif r > 70:
        vote("RSI", 0, "")
        cautions.append("It already went up a lot, so it may pull back soon")
    elif r >= 50:
        vote("RSI", 1, "Buyers are in control, not overheated")
    elif r >= 30:
        vote("RSI", -1, "Sellers are in control")
    else:
        vote("RSI", 0, "")
        cautions.append("It already fell a lot, so it may bounce back soon")

    # 5 Supertrend
    if _f(last["st"]) > 0:
        vote("Supertrend", 1, "The trend line says UP")
    else:
        vote("Supertrend", -1, "The trend line says DOWN")

    # 6 ADX
    a, pd_, md_ = _f(last["adx"]), _f(last["pdi"]), _f(last["mdi"])
    if a is None or pd_ is None or md_ is None or a < 20:
        vote("Strength", 0, "No strong direction yet")
    elif pd_ > md_:
        vote("Strength", 1, "The move is strong and buyers are leading")
    else:
        vote("Strength", -1, "The move is strong and sellers are leading")

    # 7 Bollinger
    lo_b, up_b = _f(last["bb_lo"]), _f(last["bb_up"])
    if lo_b is None or up_b is None or up_b == lo_b:
        vote("Bollinger", 0, "")
    else:
        pb = (price - lo_b) / (up_b - lo_b)
        if pb > 1:
            vote("Bollinger", 0, "")
            cautions.append("Price is stretched far above normal, so it may fall back")
        elif pb < 0:
            vote("Bollinger", 0, "")
            cautions.append("Price is stretched far below normal, so it may bounce back")
        elif pb >= 0.5:
            vote("Bollinger", 1, "Price is in the upper part of its normal range")
        else:
            vote("Bollinger", -1, "Price is in the lower part of its normal range")

    # 8 Breakout
    hi20, lo20 = d["High"].iloc[-21:-1].max(), d["Low"].iloc[-21:-1].min()
    if price > hi20:
        vote("Breakout", 1, "Price broke above its recent high")
    elif price < lo20:
        vote("Breakout", -1, "Price broke below its recent low")
    else:
        vote("Breakout", 0, "Price is still inside its recent range")

    # 9 Volume
    move = price - float(d["Close"].iloc[-1 - k])
    if rel == rel and rel >= 1.2 and move > 0:
        vote("Volume", 1, "Many more people are buying than usual")
    elif rel == rel and rel >= 1.2 and move < 0:
        vote("Volume", -1, "Many more people are selling than usual")
    else:
        vote("Volume", 0, "Normal trading activity")

    score = sum(x[1] for x in votes)
    n = len(votes)
    if score >= 5:
        verdict, side = "STRONG BUY", "BUY"
    elif score >= 3:
        verdict, side = "BUY", "BUY"
    elif score <= -5:
        verdict, side = "STRONG SELL", "SELL"
    elif score <= -3:
        verdict, side = "SELL", "SELL"
    else:
        verdict, side = "WAIT", "WAIT"

    # ---- levels: stop loss and target from the stock's own normal movement (ATR)
    sm, tm = (2.0, 4.0) if intraday else (1.5, 3.0)
    dist = max(sm * float(last["atr"]), 0.003 * price)
    sign = -1 if side == "SELL" else 1
    stop = price - sign * dist
    target = price + sign * dist * (tm / sm)

    prev_close = float(ref["Close"].iloc[-1]) if intraday else float(prev["Close"])
    chart = d[d.index.date == d.index.date[-1]] if intraday else d.tail(60)
    pattern = detect_pattern(d, a)
    return dict(price=round(price, 2), change_pct=round((price / prev_close - 1) * 100, 2), score=score, n=n,
                verdict=verdict, side=side, stop=round(stop, 2), target=round(target, 2),
                votes=votes, cautions=cautions, pattern=pattern, chart=chart)


def _pivots(arr, kind, k=3):
    out = []
    for i in range(k, len(arr) - k):
        seg = arr[i - k:i + k + 1]
        if (kind == "min" and arr[i] == seg.min()) or (kind == "max" and arr[i] == seg.max()):
            out.append(i)
    return out


def detect_pattern(d, adx_value=None):
    """Finds a simple chart pattern in plain words. Returns (name, explanation, mood) or None.
    mood: 1 = bullish, -1 = bearish, 0 = neutral."""
    o, h, l, c = (d[x].values.astype(float) for x in ("Open", "High", "Low", "Close"))
    n = len(c)
    if n < 30:
        return None
    price = c[-1]
    if price > h[-21:-1].max():
        return ("Breakout", "Price just jumped above its recent high. Buyers are taking over.", 1)
    if price < l[-21:-1].min():
        return ("Breakdown", "Price just fell below its recent low. Sellers are taking over.", -1)
    w = min(40, n)
    lw, hw = l[-w:], h[-w:]
    mins, maxs = _pivots(lw, "min"), _pivots(hw, "max")
    if len(mins) >= 2:
        i1, i2 = mins[-2], mins[-1]
        peak = hw[i1:i2 + 1].max()
        if (i2 - i1 >= 6 and i2 >= w - 18 and abs(lw[i1] - lw[i2]) / lw[i2] <= 0.01
                and peak > lw[i2] * 1.02 and price > lw[i2] * 1.01):
            return ("Double bottom", "Price fell to the same low twice and bounced both times. "
                                     "This often means it will go up.", 1)
    if len(maxs) >= 2:
        i1, i2 = maxs[-2], maxs[-1]
        dip = lw[i1:i2 + 1].min()
        if (i2 - i1 >= 6 and i2 >= w - 18 and abs(hw[i1] - hw[i2]) / hw[i2] <= 0.01
                and dip < hw[i2] * 0.98 and price < hw[i2] * 0.99):
            return ("Double top", "Price hit the same high twice and fell back both times. "
                                  "This often means it will go down.", -1)
    if c[-2] < o[-2] and c[-1] > o[-1] and o[-1] <= c[-2] and c[-1] >= o[-2]:
        return ("Bullish candle", "The last candle fully covers the red one before it. Buyers just won.", 1)
    if c[-2] > o[-2] and c[-1] < o[-1] and o[-1] >= c[-2] and c[-1] <= o[-2]:
        return ("Bearish candle", "The last candle fully covers the green one before it. Sellers just won.", -1)
    a_, b_ = slice(-10, -5), slice(-5, None)
    if l[b_].min() > l[a_].min() and h[b_].max() > h[a_].max():
        return ("Uptrend", "Each dip is higher than the last one. The price is climbing step by step.", 1)
    if l[b_].min() < l[a_].min() and h[b_].max() < h[a_].max():
        return ("Downtrend", "Each bounce is lower than the last one. The price is falling step by step.", -1)
    if adx_value is not None and adx_value < 20:
        return ("Sideways", "Price is moving in a narrow range. There is no clear direction.", 0)
    return None
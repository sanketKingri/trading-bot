import pandas as pd


def get_strike_step(symbol_name: str, price: float) -> int:
    if symbol_name in ("SENSEX", "BANK NIFTY"):
        return 100
    if symbol_name == "NIFTY 50":
        return 50
    if price >= 2000:
        return 50
    if price >= 500:
        return 10
    return 5


def generate_fo_action(name: str, df_sym: pd.DataFrame) -> dict:
    df_sym = df_sym.dropna()
    ltp = float(df_sym["Close"].iloc[-1])
    open_p = float(df_sym["Open"].iloc[0])
    change_pct = ((ltp - open_p) / open_p) * 100

    # Intraday VWAP & 9-EMA
    typical_price = (df_sym["High"] + df_sym["Low"] + df_sym["Close"]) / 3
    volume_sum = float(df_sym["Volume"].sum())
    if volume_sum > 0:
        vwap = float((typical_price * df_sym["Volume"]).sum() / volume_sum)
    else:
        vwap = ltp

    ema9 = float(df_sym["Close"].ewm(span=9, adjust=False).mean().iloc[-1])

    # 14-period Intraday RSI
    delta = df_sym["Close"].diff()
    gain = delta.clip(lower=0).rolling(14).mean().iloc[-1]
    loss = (-delta.clip(upper=0)).rolling(14).mean().iloc[-1]
    if pd.isna(loss) or loss == 0:
        rsi = 100.0
    else:
        rs = gain / loss
        rsi = float(100 - (100 / (1 + rs)))

    step = get_strike_step(name, ltp)
    atm_strike = int(round(ltp / step) * step)

    if ltp > vwap and ltp > ema9 and rsi > 55:
        action = f"BUY {atm_strike} CE (Call)"
        reason = f"Bullish: Price above VWAP ({vwap:.1f}) & 9-EMA, RSI {rsi:.0f}"
    elif ltp < vwap and ltp < ema9 and rsi < 45:
        action = f"BUY {atm_strike} PE (Put)"
        reason = f"Bearish: Price below VWAP ({vwap:.1f}) & 9-EMA, RSI {rsi:.0f}"
    else:
        action = "NO TRADE / WAIT"
        reason = f"Sideways near VWAP ({vwap:.1f}), RSI {rsi:.0f}"

    return {
        "Index / Stock": name,
        "Live Price": round(ltp, 2),
        "Intraday %": f"{change_pct:+.2f}%",
        "VWAP": round(vwap, 2),
        "RSI (14)": round(rsi, 1),
        "F&O Action (What to Buy)": action,
        "Reason": reason,
    }


def style_signal(val: str) -> str:
    text = str(val)
    if "CALL" in text or "CE" in text:
        return "background-color: #DCFCE7; color: #065F46; font-weight: 700;"
    if "PUT" in text or "PE" in text:
        return "background-color: #FEE2E2; color: #991B1B; font-weight: 700;"
    return "background-color: #FEF3C7; color: #92400E; font-weight: 700;"
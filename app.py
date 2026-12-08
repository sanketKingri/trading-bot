"""
Stock Signals dashboard: Intraday and F&O, stock by stock, with charts.
Start it with run.bat (Windows). It refreshes itself every 10 minutes.
PRACTICE / LEARNING ONLY. Not investment advice. No orders are ever placed.
"""
import datetime as dt
import html

import altair as alt
import numpy as np
import pandas as pd
import streamlit as st

import config
import core

try:
    from streamlit_autorefresh import st_autorefresh
except Exception:
    st_autorefresh = None

IST = core.IST
FNO_STOP_PCT = 0.03       # F&O (swing) view: sell if price falls 3%
FNO_TARGET_PCT = 0.06     # F&O (swing) view: sell if price rises 6%

st.set_page_config(page_title="Stock Signals", page_icon="📈", layout="wide",
                   initial_sidebar_state="collapsed")
if st_autorefresh:
    st_autorefresh(interval=config.REFRESH_MINUTES * 60 * 1000, key="auto_refresh")

CSS = """
<style>
.block-container{padding-top:1.2rem;max-width:1100px}
.hero{border-radius:18px;padding:18px 20px;background:linear-gradient(120deg,#064e3b,#1e3a8a);color:#fff;margin-bottom:14px;border:1px solid rgba(255,255,255,.12)}
.hero h1{margin:0;font-size:24px;color:#fff;padding:0}
.hero p{margin:6px 0 0 0;font-size:13px;opacity:.9}
.chip{display:inline-block;padding:3px 12px;border-radius:999px;font-size:12px;font-weight:700;margin-right:6px}
.chip-open{background:#16a34a;color:#fff}.chip-closed{background:#475569;color:#fff}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(140px,1fr));gap:10px;margin:8px 0 10px 0}
.tile{border-radius:14px;padding:12px 14px;border:1px solid rgba(148,163,184,.25);background:rgba(148,163,184,.08)}
.tile .lbl{font-size:12px;opacity:.7}.tile .val{font-size:21px;font-weight:800;margin-top:2px}
.up{color:#4ade80}.down{color:#f87171}
h3.sec{margin:18px 0 8px 0;font-size:18px}
.card{border-radius:16px;padding:14px 16px;border:1px solid rgba(148,163,184,.25);background:rgba(148,163,184,.08);margin-bottom:6px}
.card-buy{border-left:6px solid #22c55e}.card-wait{border-left:6px solid #64748b}
.tag{display:inline-block;padding:2px 10px;border-radius:999px;font-size:12px;font-weight:800;color:#fff}
.tag-buy{background:#16a34a}.tag-wait{background:#475569}
.sym{font-size:20px;font-weight:800;margin:6px 0 2px 0}
.row{display:flex;justify-content:space-between;font-size:14px;margin-top:5px}
.row b{font-weight:700}
.muted{opacity:.7;font-size:12px;margin-top:8px}
.news{display:inline-block;padding:1px 8px;border-radius:8px;font-size:11px;font-weight:700;margin-left:6px}
.news-positive{background:#14532d;color:#bbf7d0}.news-negative{background:#7f1d1d;color:#fecaca}
.news-neutral,.news-unknown{background:#334155;color:#e2e8f0}
.empty{border-radius:16px;padding:18px;border:1px dashed rgba(148,163,184,.5);text-align:center;opacity:.85}
.notice{font-size:12px;opacity:.75;margin:10px 0}
.detail{border-radius:18px;padding:6px 4px}
</style>
"""
st.markdown(CSS, unsafe_allow_html=True)


# ------------------------------------------------------------ data (cached)
@st.cache_data(ttl=86400, show_spinner=False)
def get_universe():
    return core.load_universe()


@st.cache_data(ttl=540, show_spinner=False)
def get_daily(symbols):
    return core.download(list(symbols), "6mo", "1d")


@st.cache_data(ttl=1800, show_spinner=False)
def get_news(symbol):
    return core.news_sentiment(symbol)


@st.cache_data(ttl=240, show_spinner=False)
def get_intraday_scan(symbols):
    """15-minute prices -> one row per stock plus the chart data of the latest session."""
    raw = core.download(list(symbols), "5d", "15m")
    rows, frames = [], {}
    for sym, df in raw.items():
        d = df.dropna(subset=["Close"]).copy()
        if len(d) < 30:
            continue
        d.index = d.index.tz_localize(IST) if d.index.tz is None else d.index.tz_convert(IST)
        d["day"] = d.index.date
        tp = (d["High"] + d["Low"] + d["Close"]) / 3
        cumv = d.groupby("day")["Volume"].cumsum().replace(0, np.nan)
        d["vwap"] = (tp * d["Volume"]).groupby(d["day"]).cumsum() / cumv
        d["ma"] = d["Close"].rolling(20).mean()
        d["rsi"] = core.rsi(d["Close"], config.RSI_DAYS)
        last_day = d["day"].iloc[-1]
        today, prev = d[d["day"] == last_day], d[d["day"] < last_day]
        last = d.iloc[-1]
        base, recent = d["Volume"].iloc[-23:-3].mean(), d["Volume"].iloc[-3:].mean()
        rel = recent / base if base and base > 0 else np.nan
        prev_close = prev["Close"].iloc[-1] if len(prev) else today["Open"].iloc[0]
        price, r = float(last["Close"]), float(last["rsi"])
        above_vwap, above_ma = bool(price > last["vwap"]), bool(price > last["ma"])
        rsi_ok, vol_ok = bool(config.RSI_MIN <= r <= config.RSI_MAX), bool(rel > 1)
        rows.append(dict(
            symbol=sym, price=round(price, 2), change_pct=round((price / prev_close - 1) * 100, 2),
            vwap=round(float(last["vwap"]), 2), ma=round(float(last["ma"]), 2), rsi=round(r, 1),
            rel_volume=round(float(rel), 2), above_vwap=above_vwap, above_ma=above_ma,
            rsi_ok=rsi_ok, volume_ok=vol_ok, signal=above_vwap and above_ma and rsi_ok and vol_ok))
        frames[sym] = today[["Open", "High", "Low", "Close", "vwap", "ma"]]
    out = pd.DataFrame(rows)
    if not out.empty:
        out = out.sort_values(["signal", "rel_volume"], ascending=[False, False]).reset_index(drop=True)
    return out, frames


# ------------------------------------------------------------ small helpers
def tile(label, value, cls=""):
    return '<div class="tile"><div class="lbl">%s</div><div class="val %s">%s</div></div>' % (label, cls, value)


def card_html(sym, is_buy, price, stop_pct, target_pct, news_label, foot):
    news = ('<span class="news news-%s">news: %s</span>' % (news_label, news_label)) if news_label else ""
    return (
        '<div class="card %s"><span class="tag %s">%s</span>%s'
        '<div class="sym">%s</div>'
        '<div class="row"><span>BUY at</span><b>Rs %.2f</b></div>'
        '<div class="row"><span>SELL if it falls to</span><b class="down">Rs %.2f</b></div>'
        '<div class="row"><span>SELL if it rises to</span><b class="up">Rs %.2f</b></div>'
        '<div class="muted">%s</div></div>' % (
            "card-buy" if is_buy else "card-wait", "tag-buy" if is_buy else "tag-wait",
            "BUY" if is_buy else "WAIT", news, html.escape(str(sym)),
            price, price * (1 - stop_pct), price * (1 + target_pct), foot))


def pick_stock(key, sym):
    st.session_state[key] = sym


PALETTE = {"Buy at": "#94a3b8", "Stop loss": "#f87171", "Target": "#4ade80",
           "20-avg": "#fbbf24", "VWAP": "#60a5fa"}


def candles(df, overlays, lv, label_fmt):
    """Candlestick chart with moving lines and dashed Buy / Stop loss / Target lines."""
    d = df.copy()
    if getattr(d.index, "tz", None) is not None:
        d.index = d.index.tz_convert(IST).tz_localize(None)
    d = d.reset_index()
    d = d.rename(columns={d.columns[0]: "time"})
    d["lbl"] = pd.to_datetime(d["time"]).dt.strftime(label_fmt)
    lo, hi = min(d["Low"].min(), lv["Stop loss"]), max(d["High"].max(), lv["Target"])
    pad = (hi - lo) * 0.05
    ysc = alt.Scale(domain=[float(lo - pad), float(hi + pad)], nice=False)
    x = alt.X("lbl:O", sort=None, axis=alt.Axis(title=None, labelAngle=0, labelOverlap="greedy"))
    base = alt.Chart(d).encode(x=x)
    color = alt.condition("datum.Open <= datum.Close", alt.value("#22c55e"), alt.value("#ef4444"))
    tip = [alt.Tooltip("lbl:O", title="Time"), alt.Tooltip("Open:Q", format=".2f"), alt.Tooltip("High:Q", format=".2f"),
           alt.Tooltip("Low:Q", format=".2f"), alt.Tooltip("Close:Q", format=".2f")]
    wick = base.mark_rule().encode(y=alt.Y("Low:Q", scale=ysc, axis=alt.Axis(title=None, format=".0f")),
                                   y2=alt.Y2("High:Q"), color=color, tooltip=tip)
    body = base.mark_bar(width=alt.RelativeBandSize(0.6)).encode(y=alt.Y("Open:Q", scale=ysc), y2=alt.Y2("Close:Q"),
                                                                  color=color, tooltip=tip)
    cscale = alt.Scale(domain=list(PALETTE.keys()), range=list(PALETTE.values()))
    legend = alt.Legend(title=None, orient="bottom")
    layers = [wick, body]
    for name, col in overlays.items():
        if col in d and d[col].notna().any():
            tmp = d[["lbl", col]].rename(columns={col: "v"})
            tmp["name"] = name
            layers.append(alt.Chart(tmp).mark_line(strokeWidth=2).encode(
                x=x, y=alt.Y("v:Q", scale=ysc), color=alt.Color("name:N", scale=cscale, legend=legend)))
    rl = pd.DataFrame({"name": list(lv.keys()), "v": [float(v) for v in lv.values()]})
    layers.append(alt.Chart(rl).mark_rule(strokeDash=[6, 4], strokeWidth=1.5).encode(
        y=alt.Y("v:Q", scale=ysc), color=alt.Color("name:N", scale=cscale, legend=legend)))
    return alt.layer(*layers).properties(height=340)


def render_mode(mode, sig, chart_fn, stop_pct, target_pct, foot_fn, checks_fn, intro):
    """One whole tab: summary, BUY cards with 'Open chart' buttons, search, detail panel, table."""
    st.caption(intro)
    hits = sig[sig["signal"]]
    st.markdown('<div class="tiles">%s%s%s</div>' % (
        tile("Stocks scanned", str(len(sig))),
        tile("BUY signals", str(len(hits)), "up" if len(hits) else ""),
        tile("Stop loss / target", "-%.1f%% / +%.1f%%" % (stop_pct * 100, target_pct * 100))), unsafe_allow_html=True)

    # ---- BUY cards
    st.markdown('<h3 class="sec">🟢 BUY now</h3>', unsafe_allow_html=True)
    if hits.empty:
        st.markdown('<div class="empty"><b>No buy signal right now.</b><br>That is normal. Waiting is also a '
                    'decision. The page checks again in %d minutes.</div>' % config.REFRESH_MINUTES,
                    unsafe_allow_html=True)
    else:
        top = hits.head(6)
        cols = st.columns(3)
        for i, (_, r) in enumerate(top.iterrows()):
            with cols[i % 3]:
                st.markdown(card_html(r["symbol"], True, float(r["price"]), stop_pct, target_pct,
                                      get_news(r["symbol"])[0], foot_fn(r)), unsafe_allow_html=True)
                st.button("📊 Open chart", key="%s_open_%s" % (mode, r["symbol"]),
                          on_click=pick_stock, args=("%s_sel" % mode, r["symbol"]))
        if len(hits) > len(top):
            st.caption("Top %d of %d. Use the search box below or the table for the rest." % (len(top), len(hits)))

    # ---- choose any stock + detail panel
    st.markdown('<h3 class="sec">🔎 Stock details and chart</h3>', unsafe_allow_html=True)
    options = list(sig["symbol"])
    key = "%s_sel" % mode
    if key in st.session_state and st.session_state[key] not in options:
        del st.session_state[key]
    pick = st.selectbox("Search or choose a stock", options, key=key)
    row = sig[sig["symbol"] == pick].iloc[0]
    price, is_buy = float(row["price"]), bool(row["signal"])
    label, heads = get_news(pick)
    chg = float(row["change_pct"])
    st.markdown(
        '<div class="detail"><span class="tag %s">%s</span>'
        '<span class="sym"> %s</span> &nbsp; <b>Rs %.2f</b> &nbsp; <b class="%s">%+.2f%%</b>'
        '<span class="news news-%s">news: %s</span></div>' % (
            "tag-buy" if is_buy else "tag-wait", "BUY" if is_buy else "WAIT", html.escape(pick), price,
            "up" if chg >= 0 else "down", chg, label, label), unsafe_allow_html=True)
    st.markdown('<div class="tiles">%s%s%s</div>' % (
        tile("BUY at", "Rs %.2f" % price),
        tile("SELL at stop loss", "Rs %.2f" % (price * (1 - stop_pct)), "down"),
        tile("SELL at target", "Rs %.2f" % (price * (1 + target_pct)), "up")), unsafe_allow_html=True)
    chart = chart_fn(pick, price, stop_pct, target_pct)
    if chart is not None:
        st.altair_chart(chart, width="stretch")
    st.markdown("  \n".join("%s %s" % ("✅" if ok else "❌", text) for ok, text in checks_fn(row)))
    st.caption("BUY means every line above is ✅. WAIT means at least one is ❌.")
    if heads:
        with st.expander("Latest news headlines"):
            for h in heads[:6]:
                st.write("• " + h)

    # ---- all stocks table
    with st.expander("All stocks (table)"):
        t = sig.copy()
        t.insert(1, "verdict", t["signal"].map({True: "BUY", False: "WAIT"}))
        t["buy at"] = t["price"]
        t["stop loss"] = (t["price"] * (1 - stop_pct)).round(2)
        t["target"] = (t["price"] * (1 + target_pct)).round(2)
        show = ["symbol", "verdict", "buy at", "stop loss", "target", "change_pct", "rsi", "rel_volume"]
        st.dataframe(t[show], width="stretch", hide_index=True)


# ------------------------------------------------------------ sidebar
st.sidebar.title("Controls")
symbols_all, source = get_universe()
st.sidebar.caption("Stock list: " + source)
n_intra = st.sidebar.slider("Stocks to scan for Intraday", 10, 100, 40)
st.sidebar.button("Refresh now")

# ------------------------------------------------------------ data
now = core.now_ist()
is_open = core.market_open(now)
with st.spinner("Downloading prices (first time can take a minute)..."):
    try:
        daily = get_daily(tuple(symbols_all))
    except Exception as e:
        daily = {}
        st.error("Could not download prices: %s" % e)
if not daily:
    st.error("No price data. Check your internet connection, then open the menu (top left) and click 'Refresh now'.")
    st.stop()

fno = core.scan(daily, now)
fno["change_pct"] = [round((daily[s]["Close"].iloc[-1] / daily[s]["Close"].iloc[-2] - 1) * 100, 2)
                     if len(daily[s]) > 1 else 0.0 for s in fno["symbol"]]

# the most traded stocks (price x volume) are the best for intraday
turnover = {s: float((d["Close"] * d["Volume"]).tail(20).mean()) for s, d in daily.items()}
liquid = tuple(sorted(turnover, key=turnover.get, reverse=True)[:n_intra])
try:
    intra, frames = get_intraday_scan(liquid)
except Exception as e:
    intra, frames = pd.DataFrame(), {}
    st.error("Could not download 15-minute prices: %s" % e)

# ------------------------------------------------------------ header
st.markdown(
    '<div class="hero"><h1>📈 Stock Signals</h1>'
    '<p><span class="chip %s">%s</span> Updated %s IST · refreshes every %d min · practice mode</p></div>'
    % ("chip-open" if is_open else "chip-closed", "MARKET OPEN" if is_open else "MARKET CLOSED",
       now.strftime("%d %b, %H:%M"), config.REFRESH_MINUTES), unsafe_allow_html=True)
if not is_open:
    st.info("Market is closed (9:15 am to 3:30 pm, Monday to Friday). You are seeing the last available data, not live signals.")

tab_i, tab_f, tab_rules = st.tabs(["⚡ Intraday", "📈 F&O (swing)", "📏 Rules"])

# ------------------------------------------------------------ INTRADAY
with tab_i:
    if (is_open and (core.minutes_since_open(now) < config.NO_TRADE_FIRST_MINUTES
                     or now.time() >= dt.time(*config.LAST_ENTRY))):
        st.warning("Outside the safe entry window (9:30 am to 2:45 pm). Avoid new buys right now.")
    if intra.empty:
        st.warning("No 15-minute data yet. Click 'Refresh now' in the menu, or try again in a few minutes.")
    else:
        def i_chart(sym, price, sp, tp):
            if sym not in frames:
                return None
            return candles(frames[sym], {"VWAP": "vwap", "20-avg": "ma"},
                           {"Buy at": price, "Stop loss": price * (1 - sp), "Target": price * (1 + tp)}, "%H:%M")

        def i_foot(r):
            return "Sell everything by %d:%02d pm · RSI %.0f · volume %.1fx usual" % (
                config.SQUARE_OFF[0] - 12, config.SQUARE_OFF[1], r["rsi"], r["rel_volume"])

        def i_checks(r):
            return [(r["above_vwap"], "Price is above VWAP (today's average price, Rs %.2f)" % r["vwap"]),
                    (r["above_ma"], "Price is above its 20-bar average (Rs %.2f)" % r["ma"]),
                    (r["rsi_ok"], "RSI is between %d and %d (now %.0f)" % (config.RSI_MIN, config.RSI_MAX, r["rsi"])),
                    (r["volume_ok"], "Volume is higher than usual (%.1fx)" % r["rel_volume"])]

        render_mode("intra", intra, i_chart, config.STOP_LOSS_PCT, config.TARGET_PCT, i_foot, i_checks,
                    "Buy and sell on the same day. Uses 15-minute prices of the %d most traded stocks. "
                    "Close everything by 3:15 pm." % len(intra))

# ------------------------------------------------------------ F&O
with tab_f:
    def f_chart(sym, price, sp, tp):
        d = daily[sym].copy()
        d["ma"] = d["Close"].rolling(config.MA_DAYS).mean()
        return candles(d.tail(60)[["Open", "High", "Low", "Close", "ma"]], {"20-avg": "ma"},
                       {"Buy at": price, "Stop loss": price * (1 - sp), "Target": price * (1 + tp)}, "%d %b")

    def f_foot(r):
        return "Hold a few days. Exit early if it closes below Rs %.2f (20-day average) · RSI %.0f" % (
            r["ma20"], r["rsi"])

    def f_checks(r):
        return [(r["above_ma"], "Price is above its 20-day average (Rs %.2f)" % r["ma20"]),
                (r["volume_ok"], "Volume is higher than usual (%.1fx)" % r["rel_volume"]),
                (r["rsi_ok"], "RSI is between %d and %d (now %.0f)" % (config.RSI_MIN, config.RSI_MAX, r["rsi"]))]

    render_mode("fno", fno, f_chart, FNO_STOP_PCT, FNO_TARGET_PCT, f_foot, f_checks,
                "Stocks from the NSE F&O (futures and options) list, on daily prices. Hold for a few days. "
                "This shows SHARE price levels only, not option or futures prices. These levels are not backtested yet.")

# ------------------------------------------------------------ RULES
with tab_rules:
    st.markdown("""
**Intraday: BUY only if ALL are true**
- Price is above VWAP (the average price paid today)
- Price is above its 20-bar (15-minute) average
- RSI is between %d and %d
- Volume is higher than usual
- Sell at +%.0f%%, or at -%.0f%%, or by 3:15 pm. Avoid new buys before 9:30 am and after 2:45 pm.

**F&O (swing): BUY only if ALL are true**
- Price is above its %d-day average
- Volume is higher than usual
- RSI is between %d and %d
- Sell at +%.0f%%, or at -%.0f%%, or if it closes below the 20-day average.

Always check the news tag yourself. Avoid a stock with negative news.
The Intraday numbers come from `config.py`. The F&O numbers are at the top of `app.py`.
""" % (config.RSI_MIN, config.RSI_MAX, config.TARGET_PCT * 100, config.STOP_LOSS_PCT * 100, config.MA_DAYS,
       config.RSI_MIN, config.RSI_MAX, FNO_TARGET_PCT * 100, FNO_STOP_PCT * 100))
    st.markdown('<div class="notice">⚠️ PRACTICE MODE ONLY. This is a learning tool, not investment advice. '
                'Free prices are about 15 minutes late. Past results do not promise future results.</div>',
                unsafe_allow_html=True)
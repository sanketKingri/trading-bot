"""
The dashboard. Start it with run.bat (Windows). It refreshes itself every 10 minutes.
PAPER TRADING ONLY: no real orders are ever placed.
"""
import datetime as dt
import html
import math
import os

import pandas as pd
import streamlit as st

import config
import core

try:
    from streamlit_autorefresh import st_autorefresh
except Exception:
    st_autorefresh = None

st.set_page_config(page_title="Paper Trading Bot", page_icon="📈", layout="wide",
                   initial_sidebar_state="collapsed")
if st_autorefresh:
    st_autorefresh(interval=config.REFRESH_MINUTES * 60 * 1000, key="auto_refresh")

CSS = """
<style>
.block-container{padding-top:1.2rem;max-width:1100px}
.hero{border-radius:16px;padding:16px 20px;background:linear-gradient(120deg,#0f766e,#1d4ed8);color:#fff;margin-bottom:14px}
.hero h1{margin:0;font-size:24px;color:#fff;padding:0}
.hero p{margin:4px 0 0 0;font-size:13px;opacity:.9}
.chip{display:inline-block;padding:3px 12px;border-radius:999px;font-size:12px;font-weight:700;margin-right:6px}
.chip-open{background:#16a34a;color:#fff}.chip-closed{background:#6b7280;color:#fff}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:10px;margin-bottom:10px}
.tile{border-radius:14px;padding:12px 14px;border:1px solid rgba(128,128,128,.25);background:rgba(128,128,128,.06)}
.tile .lbl{font-size:12px;opacity:.7}.tile .val{font-size:22px;font-weight:800;margin-top:2px}
.up{color:#16a34a}.down{color:#dc2626}
h3.sec{margin:18px 0 8px 0;font-size:18px}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(250px,1fr));gap:12px}
.card{border-radius:14px;padding:14px 16px;border:1px solid rgba(128,128,128,.25);background:rgba(128,128,128,.06)}
.card-buy{border-left:6px solid #16a34a}.card-sell{border-left:6px solid #dc2626}.card-skip{border-left:6px solid #9ca3af;opacity:.75}
.tag{display:inline-block;padding:2px 10px;border-radius:999px;font-size:12px;font-weight:800;color:#fff}
.tag-buy{background:#16a34a}.tag-sell{background:#dc2626}.tag-skip{background:#6b7280}.tag-hold{background:#d97706}
.sym{font-size:20px;font-weight:800;margin:6px 0 2px 0}
.row{display:flex;justify-content:space-between;font-size:14px;margin-top:5px}
.row b{font-weight:700}
.muted{opacity:.7;font-size:12px;margin-top:8px}
.news{display:inline-block;padding:1px 8px;border-radius:8px;font-size:11px;font-weight:700;margin-left:6px}
.news-positive{background:#dcfce7;color:#166534}.news-negative{background:#fee2e2;color:#991b1b}
.news-neutral,.news-unknown{background:#e5e7eb;color:#374151}
.empty{border-radius:14px;padding:18px;border:1px dashed rgba(128,128,128,.5);text-align:center;opacity:.85}
.notice{font-size:12px;opacity:.75;margin:10px 0}
</style>
"""
st.markdown(CSS, unsafe_allow_html=True)


@st.cache_data(ttl=86400, show_spinner=False)
def get_universe():
    return core.load_universe()


@st.cache_data(ttl=540, show_spinner=False)
def get_daily(symbols):
    return core.download(list(symbols), "6mo", "1d")


@st.cache_data(ttl=240, show_spinner=False)
def get_intraday(symbols):
    return core.download(list(symbols), "5d", "15m") if symbols else {}


@st.cache_data(ttl=1800, show_spinner=False)
def get_news(symbol):
    return core.news_sentiment(symbol)


def money(x):
    return ("-" if x < 0 else "") + "Rs " + format(abs(round(x)), ",")


def tile(label, value, cls=""):
    return '<div class="tile"><div class="lbl">%s</div><div class="val %s">%s</div></div>' % (label, cls, value)


# ------------------------------------------------------------ sidebar
st.sidebar.title("Controls")
symbols_all, source = get_universe()
st.sidebar.caption("Stock list: " + source)
n_scan = st.sidebar.slider("Stocks to scan", 10, max(len(symbols_all), 11), len(symbols_all))
force = st.sidebar.button("Refresh and run bot now")
st.sidebar.divider()
new_cap = st.sidebar.number_input("Dummy money (Rs)", min_value=500, value=int(config.START_CAPITAL), step=500)
if st.sidebar.button("Reset dummy account"):
    core.reset_account(new_cap)
    st.sidebar.success("Account reset to Rs %d" % new_cap)

# ------------------------------------------------------------ data + bot
now = core.now_ist()
symbols = tuple(symbols_all[:n_scan])
with st.spinner("Downloading prices (first time can take a minute)..."):
    try:
        daily = get_daily(symbols)
    except Exception as e:
        daily = {}
        st.error("Could not download prices: %s" % e)
if not daily:
    st.error("No price data. Check your internet connection, then open the menu (top left) and click "
             "'Refresh and run bot now'.")
    st.stop()

signals = core.scan(daily, now)
prices = dict(zip(signals["symbol"], signals["price"]))
state = core.load_state()
held = tuple(p["symbol"] for p in state["positions"])
intraday = get_intraday(held) if held else {}

due = force or not state["last_run"]
if not due:
    last = dt.datetime.fromisoformat(state["last_run"])
    due = (now - last).total_seconds() > 9 * 60
if due:
    core.run_engine(state, signals, prices, intraday, now, get_news)
    state = core.load_state()

eq = core.equity(state, prices)
day_pnl = eq - state["day_start_equity"]
total_pnl = eq - state["start_capital"]
is_open = core.market_open(now)

# ------------------------------------------------------------ header
st.markdown(
    '<div class="hero"><h1>📈 Paper Trading Bot</h1>'
    '<p><span class="chip %s">%s</span> Updated %s IST · refreshes every %d min · dummy money only</p></div>'
    % ("chip-open" if is_open else "chip-closed", "MARKET OPEN" if is_open else "MARKET CLOSED",
       now.strftime("%d %b, %H:%M"), config.REFRESH_MINUTES), unsafe_allow_html=True)

st.markdown('<div class="tiles">%s%s%s%s</div>' % (
    tile("Total value", money(eq), "up" if total_pnl >= 0 else "down"),
    tile("Today profit / loss", money(day_pnl), "up" if day_pnl >= 0 else "down"),
    tile("Cash", money(state["cash"])),
    tile("Trades today", "%d / %d" % (state["trades_today"], config.MAX_TRADES_PER_DAY))),
    unsafe_allow_html=True)

if state["halted"]:
    st.error("Daily loss limit reached. The bot will not buy any more today.")
if not is_open:
    st.info("Market is closed (9:15 am to 3:30 pm, Monday to Friday). You are seeing the last available data, not live signals.")

# ------------------------------------------------------------ BUY cards
hits = signals[signals["signal"]]
st.markdown('<h3 class="sec">🟢 Stocks to BUY</h3>', unsafe_allow_html=True)
if hits.empty:
    st.markdown('<div class="empty"><b>No buy signal right now.</b><br>That is normal. Waiting is also a decision. '
                'The page checks again in %d minutes.</div>' % config.REFRESH_MINUTES, unsafe_allow_html=True)
else:
    cards = []
    for _, r in hits.head(6).iterrows():
        p = float(r["price"])
        label = get_news(r["symbol"])[0]
        qty = math.floor(min(eq * config.RISK_PER_TRADE_PCT / (p * config.STOP_LOSS_PCT),
                             eq * config.MAX_POSITION_PCT / p, state["cash"] / p))
        limit_hit = state["trades_today"] >= config.MAX_TRADES_PER_DAY
        skip = qty < 1 or limit_hit
        if limit_hit:
            tag_text, why = "LIMIT REACHED", "Today's maximum of %d trades is used" % config.MAX_TRADES_PER_DAY
        elif qty < 1:
            tag_text, why = "TOO COSTLY", "Not enough dummy money for 1 share"
        else:
            tag_text, why = "BUY", "You can buy about %d share(s)" % qty
        cards.append(
            '<div class="card %s"><span class="tag %s">%s</span><span class="news news-%s">news: %s</span>'
            '<div class="sym">%s</div>'
            '<div class="row"><span>Buy near</span><b>Rs %.2f</b></div>'
            '<div class="row"><span>Sell if it falls to</span><b class="down">Rs %.2f</b></div>'
            '<div class="row"><span>Sell if it rises to</span><b class="up">Rs %.2f</b></div>'
            '<div class="muted">%s · RSI %.0f · volume %.1fx usual</div></div>' % (
                "card-skip" if skip else "card-buy", "tag-skip" if skip else "tag-buy",
                tag_text, label, label, html.escape(r["symbol"]), p,
                p * (1 - config.STOP_LOSS_PCT), p * (1 + config.TARGET_PCT),
                why, r["rsi"], r["rel_volume"]))
    st.markdown('<div class="grid">%s</div>' % "".join(cards), unsafe_allow_html=True)
    st.markdown('<div class="notice">Also sell at %d:%02d pm if neither price is reached. '
                'The bot skips stocks with negative news. Prices are about 15 minutes old.</div>'
                % (config.SQUARE_OFF[0] - 12, config.SQUARE_OFF[1]), unsafe_allow_html=True)

# ------------------------------------------------------------ SELL cards (open positions)
st.markdown('<h3 class="sec">🔴 Your open positions and where to SELL</h3>', unsafe_allow_html=True)
if not state["positions"]:
    st.markdown('<div class="empty">No open positions. The bot is not holding anything.</div>', unsafe_allow_html=True)
else:
    cards = []
    for p in state["positions"]:
        last = prices.get(p["symbol"], p["entry"])
        pnl = (last - p["entry"]) * p["qty"]
        cards.append(
            '<div class="card card-sell"><span class="tag tag-hold">HOLDING</span>'
            '<div class="sym">%s <span class="muted">x%d</span></div>'
            '<div class="row"><span>Bought at</span><b>Rs %.2f</b></div>'
            '<div class="row"><span>Now</span><b>Rs %.2f</b></div>'
            '<div class="row"><span>Profit / loss</span><b class="%s">%s</b></div>'
            '<div class="row"><span>SELL at stop loss</span><b class="down">Rs %.2f</b></div>'
            '<div class="row"><span>SELL at target</span><b class="up">Rs %.2f</b></div>'
            '<div class="muted">Latest sell time: %d:%02d pm today</div></div>' % (
                html.escape(p["symbol"]), p["qty"], p["entry"], last, "up" if pnl >= 0 else "down",
                money(pnl), p["stop"], p["target"], config.SQUARE_OFF[0] - 12, config.SQUARE_OFF[1]))
    st.markdown('<div class="grid">%s</div>' % "".join(cards), unsafe_allow_html=True)

st.markdown('<div class="notice">⚠️ DUMMY MONEY ONLY. This is a learning tool, not investment advice. '
            'Free prices are delayed. Past results do not promise future results.</div>', unsafe_allow_html=True)

# ------------------------------------------------------------ details
tab_tr, tab_chart, tab_all, tab_log, tab_rules = st.tabs(
    ["📒 Trade history", "📊 Chart", "🔎 All stocks", "🤖 Bot activity", "📏 Rules"])

with tab_tr:
    if os.path.exists(core.TRADES_FILE):
        t = pd.read_csv(core.TRADES_FILE)
        sells = t[t["side"] == "SELL"]
        if not sells.empty:
            pnl = pd.to_numeric(sells["pnl_rs"])
            st.markdown('<div class="tiles">%s%s%s</div>' % (
                tile("Closed trades", str(len(sells))),
                tile("Win rate", "%.0f%%" % (100 * (pnl > 0).mean())),
                tile("Total profit / loss", money(pnl.sum()), "up" if pnl.sum() >= 0 else "down")),
                unsafe_allow_html=True)
        st.dataframe(t.iloc[::-1], width="stretch", hide_index=True)
        st.caption("Full log is saved in trades.csv. Judge the bot after 2-3 months, not 2-3 days.")
    else:
        st.write("No trades yet.")

with tab_chart:
    pick = st.selectbox("Stock", list(daily.keys()))
    d = daily[pick].copy()
    d["20-day average"] = d["Close"].rolling(config.MA_DAYS).mean()
    st.line_chart(d[["Close", "20-day average"]].tail(90))

with tab_all:
    st.write("%d stocks scanned, %d match the buy rules." % (len(signals), len(hits)))
    show = signals.copy()
    for col in ["above_ma", "volume_ok", "rsi_ok", "signal"]:
        show[col] = show[col].map({True: "yes", False: "no"})
    st.dataframe(show, width="stretch", hide_index=True)

with tab_log:
    if state["log"]:
        for line in reversed(state["log"]):
            st.write(line)
    else:
        st.write("Nothing yet.")

with tab_rules:
    st.markdown("""
**Buy only if ALL are true**
- Stock is on the NSE F&O list
- Price is above its %d-day average
- Today's volume is higher than usual
- RSI is between %d and %d
- News is not negative
- Not in the first %d minutes after 9:15 am, and not after 2:45 pm

**Sell when ANY happens**
- Price rises %.0f%% (target)
- Price falls %.0f%% (stop loss)
- It is 3:15 pm

**Safety**
- Maximum %d trades a day, risk %.0f%% of money per trade, never more than %.0f%% of money in one stock
- Stop buying for the day if down %.0f%%

Change these numbers in `config.py`.
""" % (config.MA_DAYS, config.RSI_MIN, config.RSI_MAX, config.NO_TRADE_FIRST_MINUTES,
       config.TARGET_PCT * 100, config.STOP_LOSS_PCT * 100, config.MAX_TRADES_PER_DAY,
       config.RISK_PER_TRADE_PCT * 100, config.MAX_POSITION_PCT * 100, config.DAILY_LOSS_LIMIT_PCT * 100))

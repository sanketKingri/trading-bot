"""
Stock Signals: Intraday and F&O (Call / Put). Simple, colourful, phone friendly.
Start it with run.bat (Windows). It refreshes itself every 10 minutes.
PRACTICE / LEARNING ONLY. Not investment advice. No orders are ever placed.
"""
import datetime as dt
import html
import time
from concurrent.futures import ThreadPoolExecutor

import altair as alt
import pandas as pd
import streamlit as st
import yfinance as yf

import config
import core
import indicators as ind

try:
    from streamlit_autorefresh import st_autorefresh
except Exception:
    st_autorefresh = None

try:
    import live_feed  # Angel One live prices (optional)
except Exception:
    live_feed = None

IST = core.IST

# name on screen, Yahoo ticker, strike gap used for the nearest strike
INDEXES = [("NIFTY 50", "^NSEI", 50), ("BANK NIFTY", "^NSEBANK", 100),
           ("SENSEX", "^BSESN", 100), ("CRUDE OIL", "CL=F", 50)]
INDEX_NEWS = {"NIFTY 50": "NIFTY 50", "BANK NIFTY": "BANK NIFTY", "SENSEX": "SENSEX", "CRUDE OIL": "MCX CRUDE OIL"}

st.set_page_config(page_title="Stock Signals", page_icon="📈", layout="wide",
                   initial_sidebar_state="collapsed")


def angel_creds():
    """Reads your Angel One details from .streamlit/secrets.toml (only on your own laptop)."""
    try:
        sec = st.secrets.get("angel_one")
        if sec and all(sec.get(k) for k in ("api_key", "client_code", "pin", "totp_secret")):
            return dict(sec)
    except Exception:
        pass
    return None


CREDS = angel_creds() if live_feed else None
REFRESH_SECONDS = 60 if CREDS else config.REFRESH_MINUTES * 60
REFRESH_TEXT = "1 min" if CREDS else "%d min" % config.REFRESH_MINUTES
if st_autorefresh:
    st_autorefresh(interval=REFRESH_SECONDS * 1000, key="auto_refresh")

CSS = """
<style>
.block-container{padding-top:1.2rem;max-width:1100px}
.hero{border-radius:20px;padding:20px 22px;background:linear-gradient(120deg,#0f766e,#1d4ed8 55%,#7c3aed);color:#fff;margin-bottom:14px;box-shadow:0 8px 24px rgba(29,78,216,.25)}
.hero h1{margin:0;font-size:25px;color:#fff;padding:0}
.hero p{margin:6px 0 0 0;font-size:13px;opacity:.92}
.chip{display:inline-block;padding:3px 12px;border-radius:999px;font-size:12px;font-weight:700;margin-right:6px}
.chip-live{background:#dc2626;color:#fff}.chip-delay{background:#b45309;color:#fff}
.chip-open{background:#16a34a;color:#fff}.chip-closed{background:rgba(15,23,42,.55);color:#fff}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(140px,1fr));gap:10px;margin:8px 0 10px 0}
.tile{border-radius:14px;padding:12px 14px;border:1px solid rgba(148,163,184,.22);background:rgba(148,163,184,.08);border-top:3px solid #38bdf8}
.tile.t-up{border-top-color:#22c55e}.tile.t-down{border-top-color:#ef4444}.tile.t-warn{border-top-color:#f59e0b}.tile.t-buy{border-top-color:#a78bfa}
.tile .lbl{font-size:12px;opacity:.75}.tile .val{font-size:21px;font-weight:800;margin-top:2px}
.up{color:#4ade80}.down{color:#f87171}
h3.sec{margin:22px 0 8px 0;font-size:18px;padding-left:10px;border-left:5px solid #38bdf8}
h3.sec-up{border-left-color:#22c55e}h3.sec-down{border-left-color:#ef4444}h3.sec-idx{border-left-color:#f59e0b}h3.sec-find{border-left-color:#a78bfa}
.card{border-radius:18px;padding:14px 16px;border:1px solid rgba(148,163,184,.22);margin-bottom:6px}
.card-buy{border-left:6px solid #22c55e;background:linear-gradient(135deg,rgba(34,197,94,.16),rgba(148,163,184,.05))}
.card-sell{border-left:6px solid #ef4444;background:linear-gradient(135deg,rgba(239,68,68,.16),rgba(148,163,184,.05))}
.card-wait{border-left:6px solid #64748b;background:rgba(148,163,184,.08)}
.tag{display:inline-block;padding:3px 11px;border-radius:999px;font-size:12px;font-weight:800;color:#fff}
.tag-buy{background:#16a34a}.tag-sell{background:#dc2626}.tag-wait{background:#475569}
.sym{font-size:21px;font-weight:800;margin:7px 0 2px 0}
.row{display:flex;justify-content:space-between;gap:10px;font-size:14px;margin-top:6px}
.row b{font-weight:700;white-space:nowrap}
.big{font-size:19px;font-weight:800;color:#fde68a}
.dots{font-size:12px;letter-spacing:2px;opacity:.9;margin-top:8px}
.muted{opacity:.7;font-size:12px;margin-top:8px}
.news{display:inline-block;padding:1px 8px;border-radius:8px;font-size:11px;font-weight:700;margin-left:6px}
.news-positive{background:#14532d;color:#bbf7d0}.news-negative{background:#7f1d1d;color:#fecaca}
.news-neutral,.news-unknown{background:#334155;color:#e2e8f0}
.empty{border-radius:16px;padding:18px;border:1px dashed rgba(148,163,184,.5);text-align:center;opacity:.85}
.notice{font-size:12px;opacity:.75;margin:10px 0}
.verdict{border-radius:18px;padding:16px 18px;margin:10px 0;color:#fff}
.verdict h2{margin:0;font-size:22px;color:#fff;padding:0}
.verdict p{margin:6px 0 0 0;font-size:14px;opacity:.95}
.v-buy{background:linear-gradient(120deg,#15803d,#0d9488)}.v-sell{background:linear-gradient(120deg,#b91c1c,#be185d)}.v-wait{background:linear-gradient(120deg,#475569,#334155)}
.pattern{border-radius:14px;padding:10px 14px;margin:8px 0;font-size:14px;border:1px solid rgba(148,163,184,.25);background:rgba(148,163,184,.08)}
.pattern.p-up{border-left:5px solid #22c55e}.pattern.p-down{border-left:5px solid #ef4444}.pattern.p-flat{border-left:5px solid #f59e0b}
.warnbox{border-radius:12px;padding:10px 14px;background:#7f1d1d;color:#fecaca;font-size:13px;margin:8px 0}
</style>
"""
st.markdown(CSS, unsafe_allow_html=True)


# ------------------------------------------------------------ data (cached)
@st.cache_data(ttl=86400, show_spinner=False)
def get_universe():
    return core.load_universe()


@st.cache_data(ttl=540, show_spinner=False)
def get_daily(symbols):
    return core.download(list(symbols), "1y", "1d")


@st.cache_data(ttl=600, show_spinner=False)
def get_news(symbol):
    return core.news_sentiment(INDEX_NEWS.get(symbol, symbol))


NEWS_NOW = {}


@st.cache_data(ttl=600, show_spinner=False)
def get_news_many(names):
    """Fetches news for many names at the same time instead of one by one."""
    def one(s):
        try:
            return core.news_sentiment(INDEX_NEWS.get(s, s))
        except Exception:
            return ("unknown", [])
    with ThreadPoolExecutor(max_workers=8) as ex:
        return dict(zip(names, ex.map(one, names)))


def _yf_one(ticker):
    df = yf.download(ticker, period="1y", interval="1d", auto_adjust=True, progress=False, threads=False)
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = df.columns.get_level_values(0)
    df = df.dropna(subset=["Close"])
    if getattr(df.index, "tz", None) is not None:
        df.index = df.index.tz_localize(None)
    return df


@st.cache_data(ttl=540, show_spinner=False)
def get_indexes():
    """Nifty, Bank Nifty, Sensex and Crude Oil (crude is changed to rupees: global price x dollar rate)."""
    out = {}
    try:
        fx = float(_yf_one("INR=X")["Close"].iloc[-1])
    except Exception:
        fx = None
    for name, ticker, _ in INDEXES:
        try:
            df = _yf_one(ticker)
        except Exception:
            continue
        if len(df) < 60:
            continue
        if ticker == "CL=F":
            if not fx:
                continue
            df = df.copy()
            df[["Open", "High", "Low", "Close"]] = df[["Open", "High", "Low", "Close"]] * fx
        out[name] = df
    return out


@st.cache_data(ttl=120, show_spinner=False)
def get_intraday_raw(symbols):
    """15-minute prices (Yahoo, about 15 minutes late)."""
    return core.download(list(symbols), "5d", "15m")


# ---- Angel One live feed (optional)
@st.cache_resource(show_spinner=False)
def _live_holder():
    return {"sess": None, "at": 0.0, "msg": "", "try_at": 0.0, "master": None, "master_at": 0.0}


def get_live():
    """Logs in to Angel One by itself (about once a day). Returns (session or None, message)."""
    if not CREDS:
        return None, ""
    h, now_t = _live_holder(), time.time()
    if h["sess"] and now_t - h["at"] < 5 * 3600:
        return h["sess"], "ok"
    if now_t - h["try_at"] < 120:  # do not hammer the login after a failure
        return None, h["msg"] or "waiting to retry"
    h["try_at"] = now_t
    sess, msg = live_feed.login(CREDS["api_key"], CREDS["client_code"], CREDS["pin"], CREDS["totp_secret"])
    h["sess"], h["msg"], h["at"] = sess, msg, now_t
    return sess, msg


def get_master():
    h, now_t = _live_holder(), time.time()
    if h["master"] is not None and now_t - h["master_at"] < 18 * 3600:
        return h["master"]
    try:
        h["master"], h["master_at"] = live_feed.load_master(), now_t
    except Exception:
        h["master"] = None
    return h["master"]


@st.cache_data(ttl=30, show_spinner=False)
def get_spots(_sess, _master, symbols, today_iso):
    return live_feed.spot_prices(_sess, _master, list(symbols), dt.date.fromisoformat(today_iso))


@st.cache_data(ttl=20, show_spinner=False)
def get_options(_sess, _master, wants, today_iso):
    """wants = ((name, side, price), ...). Returns {name: real option contract + its price now}."""
    today, found = dt.date.fromisoformat(today_iso), {}
    for key, side, price in wants:
        c = live_feed.pick_option(_master, key, price, side, today)
        if c:
            found[key] = c
    by_exch = {}
    for c in found.values():
        by_exch.setdefault(c["exch"], []).append(c["token"])
    prices = live_feed.fetch_ltp(_sess, by_exch) if by_exch else {}
    out = {}
    for key, c in found.items():
        p = prices.get((c["exch"], c["token"]))
        if p:
            out[key] = dict(c, ltp=p)
    return out


def apply_spots(raw_map, spots):
    """Puts the live price on the newest candle, so signals use today's real price."""
    out = {}
    for sym, df in raw_map.items():
        p = spots.get(sym)
        if p and len(df):
            d = df.copy()
            i = d.index[-1]
            d.loc[i, "Close"] = p
            d.loc[i, "High"] = max(float(d.loc[i, "High"]), p)
            d.loc[i, "Low"] = min(float(d.loc[i, "Low"]), p)
            out[sym] = d
        else:
            out[sym] = df
    return out


def rescale_to(df, live_price):
    """Crude Oil: moves the world-price history to the real MCX price level."""
    d = df.copy()
    ratio = live_price / float(d["Close"].iloc[-1])
    d[["Open", "High", "Low", "Close"]] = d[["Open", "High", "Low", "Close"]] * ratio
    return d


def add_options(mode, pairs):
    """Live mode only: finds the real option contract and its price for each (name, analysis) pair."""
    if mode != "fno" or LIVE is None or MASTER is None:
        return
    wants = tuple((k, a["side"], round(a["price"], 1)) for k, a in pairs if a["side"] != "WAIT" and "opt" not in a)
    if not wants:
        return
    found = get_options(LIVE, MASTER, wants, str(TODAY))
    for k, a in pairs:
        o = found.get(k)
        if o and "opt" not in a:
            o = dict(o)
            move_sl, move_tp = abs(a["price"] - a["stop"]), abs(a["target"] - a["price"])
            o["stop"] = round(max(o["ltp"] - 0.5 * move_sl, 0.3 * o["ltp"]), 2)  # estimate: option moves ~half of the stock
            o["target"] = round(o["ltp"] + 0.5 * move_tp, 2)
            a["opt"] = o


# ------------------------------------------------------------ small helpers
def strike_step(price):
    for limit, step in [(100, 2.5), (250, 5), (500, 10), (1000, 20), (2500, 50), (5000, 100), (1e12, 200)]:
        if price <= limit:
            return step


def strike_text(a):
    """Nearest strike, for example '1,480 CE'. Gaps between strikes differ, so users must pick the closest one."""
    step = a["step"]
    k = round(a["price"] / step) * step
    num = "{:,.1f}".format(k) if step < 5 else "{:,.0f}".format(k)
    return "%s %s" % (num, "CE" if a["side"] == "BUY" else "PE")


def opt_title(o):
    k = o["strike"]
    return "%s %s %s" % (o["name"], "{:,.1f}".format(k) if k != int(k) else "{:,.0f}".format(k), o["kind"])


def rs(x):
    return "Rs {:,.2f}".format(x)


def tile(label, value, cls=""):
    return '<div class="tile %s"><div class="lbl">%s</div><div class="val">%s</div></div>' % (cls, label, value)


def side_cls(side):
    return {"BUY": "buy", "SELL": "sell"}.get(side, "wait")


def dots(a):
    n = min(5, abs(a["score"]))
    return "●" * n + "○" * (5 - n)


def tag_text(a, mode):
    strong = "STRONG " if abs(a["score"]) >= 5 else ""
    if a["side"] == "WAIT":
        return "WAIT"
    if mode == "fno":
        return strong + ("BUY CALL" if a["side"] == "BUY" else "BUY PUT")
    return strong + ("▲ BUY" if a["side"] == "BUY" else "▼ SELL")


def card_html(sym, a, news_label, mode):
    s = side_cls(a["side"])
    news = ('<span class="news news-%s">news: %s</span>' % (news_label, news_label)) if news_label else ""
    head = '<div class="card card-%s"><span class="tag tag-%s">%s</span>%s<div class="sym">%s</div>' % (
        s, s, tag_text(a, mode), news, html.escape(a["title"]))
    if a["side"] == "WAIT":
        return head + '<div class="row"><span>Price now</span><b>%s</b></div><div class="muted">No clear trade right now</div></div>' % rs(a["price"])
    if mode == "fno" and a.get("opt"):
        o = a["opt"]
        rows = ('<div class="row"><span>Buy this option</span><b class="big">%s</b></div>'
                '<div class="row"><span>Option price now</span><b>%s</b></div>'
                '<div class="row"><span>Take profit at about</span><b class="up">%s</b></div>'
                '<div class="row"><span>Exit at about</span><b class="down">%s</b></div>'
                '<div class="muted">Expiry %s · Lot %d</div>') % (
            opt_title(o), rs(o["ltp"]), rs(o["target"]), rs(o["stop"]), o["expiry"].strftime("%d %b"), o["lot"])
    elif mode == "fno":
        u = a["unit"]
        up = a["side"] == "BUY"
        rows = ('<div class="row"><span>Buy this option</span><b class="big">%s</b></div>'
                '<div class="row"><span>%s price now</span><b>%s</b></div>'
                '<div class="row"><span>Take profit when %s %s</span><b class="up">%s</b></div>'
                '<div class="row"><span>Exit if %s %s</span><b class="down">%s</b></div>') % (
            strike_text(a), u.capitalize(), rs(a["price"]),
            u, "reaches" if up else "falls to", rs(a["target"]),
            u, "falls to" if up else "rises to", rs(a["stop"]))
    else:
        if a["side"] == "BUY":
            l1, l2, l3 = "BUY at", "Sell for profit at", "Sell to stop loss at"
        else:
            l1, l2, l3 = "SELL (short) at", "Buy back for profit at", "Buy back to stop loss at"
        rows = ('<div class="row"><span>%s</span><b class="big">%s</b></div>'
                '<div class="row"><span>%s</span><b class="up">%s</b></div>'
                '<div class="row"><span>%s</span><b class="down">%s</b></div>') % (
            l1, rs(a["price"]), l2, rs(a["target"]), l3, rs(a["stop"]))
    return head + rows + '<div class="dots">Confidence %s</div></div>' % dots(a)


def pick_stock(mode, sym):
    st.session_state["%s_sel" % mode] = sym
    st.session_state["scroll_%s" % mode] = True


def scroll_to(anchor):
    """Moves the page down to the analysis panel."""
    js = ('setTimeout(function(){var el=document.getElementById("%s");'
          'if(el){el.scrollIntoView({behavior:"smooth",block:"start"});}},500);' % anchor)
    try:
        st.html("<script>%s</script>" % js, unsafe_allow_javascript=True)
    except Exception:
        try:
            import streamlit.components.v1 as components
            components.html("<script>%s</script>" % js.replace("document.getElementById",
                                                                "window.parent.document.getElementById"), height=0)
        except Exception:
            pass


PALETTE = {"Buy at": "#38bdf8", "Sell at": "#38bdf8", "Stop loss": "#f87171", "Target": "#4ade80"}


def candles(a, label_fmt):
    """Plain candlestick chart. Dashed lines = where to enter, take profit and stop. Pattern name on the last candle."""
    d = a["chart"][["Open", "High", "Low", "Close"]].copy()
    if getattr(d.index, "tz", None) is not None:
        d.index = d.index.tz_convert(IST).tz_localize(None)
    d = d.reset_index()
    d = d.rename(columns={d.columns[0]: "time"})
    d["lbl"] = pd.to_datetime(d["time"]).dt.strftime(label_fmt)
    show_lines = a["side"] != "WAIT"
    lo, hi = d["Low"].min(), d["High"].max()
    if show_lines:
        lo, hi = min(lo, a["stop"], a["target"]), max(hi, a["stop"], a["target"])
    pad = (hi - lo) * 0.06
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
    layers = [wick, body]
    if show_lines:
        names = ["Buy at" if a["side"] == "BUY" else "Sell at", "Stop loss", "Target"]
        rl = pd.DataFrame({"name": names, "v": [a["price"], a["stop"], a["target"]]})
        cscale = alt.Scale(domain=names, range=[PALETTE[n] for n in names])
        layers.append(alt.Chart(rl).mark_rule(strokeDash=[6, 4], strokeWidth=1.6).encode(
            y=alt.Y("v:Q", scale=ysc),
            color=alt.Color("name:N", scale=cscale, legend=alt.Legend(title=None, orient="bottom"))))
    if a.get("pattern"):
        last = d.iloc[[-1]].copy()
        last["t"] = a["pattern"][0]
        col = {1: "#4ade80", -1: "#f87171", 0: "#fbbf24"}[a["pattern"][2]]
        layers.append(alt.Chart(last).mark_text(align="right", dx=-2, dy=-12, fontWeight="bold", fontSize=13,
                                                color=col).encode(x=x, y=alt.Y("High:Q", scale=ysc), text="t:N"))
    return alt.layer(*layers).properties(height=340)


def show_cards(items, mode, ncols=3):
    cols = st.columns(ncols)
    for i, (sym, a) in enumerate(items):
        with cols[i % ncols]:
            st.markdown(card_html(sym, a, (NEWS_NOW.get(sym) or get_news(sym))[0], mode), unsafe_allow_html=True)
            st.button("📊 Analyze stock and chart", key="%s_open_%s" % (mode, sym),
                      on_click=pick_stock, args=(mode, sym))


def why_lines(a):
    lines = []

    # Read explanations supplied by the indicators module
    votes = a.get("votes", [])
    reasons = a.get("reasons", [])

    for reason in reasons:
        if reason:
            lines.append("📊 " + str(reason))

    for vote in votes:
        if not isinstance(vote, (tuple, list)) or len(vote) < 3:
            continue

        try:
            score = float(vote[-2])
            description = vote[-1]

            if not description:
                continue

            if a["side"] == "BUY" and score > 0:
                lines.append("🟢 " + str(description))
            elif a["side"] == "SELL" and score < 0:
                lines.append("🔴 " + str(description))
            elif a["side"] == "WAIT" and score != 0:
                lines.append("📊 " + str(description))

        except (TypeError, ValueError):
            continue

    cautions = a.get("cautions", [])

    result = lines[:6]
    result.extend(["⚠️ " + str(c) for c in cautions])

    return result or ["Signals are mixed. No clear explanation available."]


def verdict_box(a, mode):
    if a["side"] == "WAIT":
        return ('<div class="verdict v-wait"><h2>⏸ WAIT</h2><p>No clear trade right now. Waiting is also a decision.</p></div>')
    up = a["side"] == "BUY"
    if mode == "fno":
        h = "▲ Going UP: BUY CALL option" if up else "▼ Going DOWN: BUY PUT option"
        p = ("Buy the CALL option shown below. It earns money when the price goes up." if up else
             "Buy the PUT option shown below. It earns money when the price goes down.")
    else:
        h = "▲ Going UP: BUY" if up else "▼ Going DOWN: SELL"
        p = ("Buy now, sell at the profit price. Sell everything by 3:15 pm." if up else
             "If you hold this stock, sell it. Short selling is risky for beginners. Close by 3:15 pm.")
    return '<div class="verdict v-%s"><h2>%s</h2><p>%s</p></div>' % ("buy" if up else "sell", h, p)


def render_mode(mode, results, intro, special=None):
    """One whole tab: cards, search box, analysis panel at the bottom, simple table."""
    st.caption(intro)
    special = special or {}
    stocks = {k: v for k, v in results.items() if k not in special}
    ranked = sorted(stocks.items(), key=lambda kv: kv[1]["score"], reverse=True)
    ups = [(s, a) for s, a in ranked if a["side"] == "BUY"]
    downs = [(s, a) for s, a in reversed(ranked) if a["side"] == "SELL"]
    key = "%s_sel" % mode
    all_names = list(special.keys()) + [s for s, _ in ranked]
    guess = st.session_state.get(key) if st.session_state.get(key) in all_names else (all_names[0] if all_names else None)
    add_options(mode, list(special.items()) + ups[:6] + downs[:6] + ([(guess, results[guess])] if guess else []))
    shown = tuple(dict.fromkeys([s for s, _ in list(special.items()) + ups[:6] + downs[:6]]))
    NEWS_NOW.update(get_news_many(shown))
    up_word, down_word = ("BUY CALL", "BUY PUT") if mode == "fno" else ("Going up", "Going down")
    st.markdown('<div class="tiles">%s%s%s%s</div>' % (
        tile("Stocks checked", str(len(stocks))),
        tile(up_word, str(len(ups)), "t-up"), tile(down_word, str(len(downs)), "t-down"),
        tile("Not clear", str(len(stocks) - len(ups) - len(downs)), "t-warn")), unsafe_allow_html=True)

    if special:
        st.markdown('<h3 class="sec sec-idx">🏦 Markets: Nifty, Bank Nifty, Sensex, Crude Oil</h3>', unsafe_allow_html=True)
        show_cards(list(special.items()), mode, ncols=2)

    if mode == "fno":
        t_up, t_down = "🟢 BUY CALL: stocks going UP", "🔴 BUY PUT: stocks going DOWN"
    else:
        t_up, t_down = "🟢 Going UP: BUY", "🔴 Going DOWN: SELL"
    st.markdown('<h3 class="sec sec-up">%s</h3>' % t_up, unsafe_allow_html=True)
    if not ups:
        st.markdown('<div class="empty"><b>Nothing to buy right now.</b><br>That is normal. The page checks again in '
                    '%s.</div>' % REFRESH_TEXT, unsafe_allow_html=True)
    else:
        show_cards(ups[:6], mode)
        if len(ups) > 6:
            st.caption("Top 6 of %d. Use the search box below for the others." % len(ups))
    st.markdown('<h3 class="sec sec-down">%s</h3>' % t_down, unsafe_allow_html=True)
    if not downs:
        st.markdown('<div class="empty">Nothing falling strongly right now.</div>', unsafe_allow_html=True)
    else:
        show_cards(downs[:6], mode)
        if len(downs) > 6:
            st.caption("Top 6 of %d. Use the search box below for the others." % len(downs))

    # ---------------- analysis panel (the page scrolls here when you tap "Analyze stock and chart")
    st.markdown('<div id="detail-%s" style="scroll-margin-top:70px"></div><h3 class="sec sec-find">🔎 Analysis and chart</h3>' % mode,
                unsafe_allow_html=True)
    options = list(special.keys()) + [s for s, _ in ranked]
    key = "%s_sel" % mode
    if key in st.session_state and st.session_state[key] not in options:
        del st.session_state[key]
    pick = st.selectbox("Search or choose a stock", options, key=key)
    if st.session_state.pop("scroll_%s" % mode, False):
        scroll_to("detail-%s" % mode)
    a = results[pick]
    add_options(mode, [(pick, a)])
    label, heads = get_news(pick)
    chg = a["change_pct"]
    st.markdown('<span class="sym">%s</span> &nbsp; <b>%s</b> &nbsp; <b class="%s">%+.2f%%</b>'
                '<span class="news news-%s">news: %s</span>' % (
                    html.escape(a["title"]), rs(a["price"]), "up" if chg >= 0 else "down", chg, label, label),
                unsafe_allow_html=True)
    st.markdown(verdict_box(a, mode), unsafe_allow_html=True)
    if label == "negative" and a["side"] == "BUY":
        st.markdown('<div class="warnbox">⚠️ The chart says BUY but the news is negative. Read the headlines below '
                    'first.</div>', unsafe_allow_html=True)

    if a["side"] != "WAIT":
        up = a["side"] == "BUY"
        if mode == "fno" and a.get("opt"):
            o = a["opt"]
            tiles = (tile("Buy this option", opt_title(o), "t-buy"), tile("Option price now", rs(o["ltp"])),
                     tile("Take profit at about", rs(o["target"]), "t-up"),
                     tile("Exit at about", rs(o["stop"]), "t-down"))
        elif mode == "fno":
            u = a["unit"]
            tiles = (tile("Buy this option", strike_text(a), "t-buy"),
                     tile("%s price now" % u.capitalize(), rs(a["price"])),
                     tile("Take profit at", rs(a["target"]), "t-up"),
                     tile("Exit (stop loss) at", rs(a["stop"]), "t-down"))
        else:
            l1, l2, l3 = (("BUY at", "Sell for profit at", "Sell to stop loss at") if up else
                          ("SELL (short) at", "Buy back for profit at", "Buy back to stop loss at"))
            tiles = (tile(l1, rs(a["price"]), "t-buy"), tile(l2, rs(a["target"]), "t-up"),
                     tile(l3, rs(a["stop"]), "t-down"))
        st.markdown('<div class="tiles">%s</div>' % "".join(tiles), unsafe_allow_html=True)
        if mode == "fno" and a.get("opt"):
            o = a["opt"]
            st.caption("Live option price. Expiry %s, lot size %d. The profit and exit prices are estimates, because an "
                       "option near today's price moves about half as much as the %s. The %s is Rs %s now. Take profit "
                       "when it reaches Rs %s. Exit if it falls to Rs %s." % (
                           o["expiry"].strftime("%d %b %Y"), o["lot"], a["unit"], a["unit"],
                           "{:,.2f}".format(a["price"]), "{:,.2f}".format(a["target"]), "{:,.2f}".format(a["stop"])))
        elif mode == "fno":
            st.caption("The prices above are for the %s, not for the option. The free data has no option prices. "
                       "Open this strike in your trading app and pick the nearest one if the exact number is not "
                       "listed. Choose the current expiry." % a["unit"])

    pat = a.get("pattern")
    if pat:
        cls = {1: "p-up", -1: "p-down", 0: "p-flat"}[pat[2]]
        st.markdown('<div class="pattern %s">📐 <b>Pattern: %s</b><br>%s</div>' % (cls, pat[0], pat[1]),
                    unsafe_allow_html=True)
    else:
        st.markdown('<div class="pattern p-flat">📐 No clear chart pattern right now.</div>', unsafe_allow_html=True)

    chart = candles(a, "%H:%M" if mode == "intra" else "%d %b")
    try:
        st.altair_chart(chart, width="stretch")
    except TypeError:
        st.altair_chart(chart, use_container_width=True)

    st.markdown("**Why?**")
    st.markdown("  \n".join(why_lines(a)) or "Signals are mixed.")
    if heads:
        with st.expander("📰 Latest news (updates every 10 minutes)", expanded=True):
            for h in heads[:6]:
                st.write("• " + h)

    with st.expander("All stocks (table)"):
        rows = []
        for sy, x in list(special.items()) + ranked:
            if x["side"] == "WAIT":
                todo = "WAIT"
            elif mode == "fno":
                nm = opt_title(x["opt"]) if x.get("opt") else strike_text(x)
                todo = ("BUY CALL " if x["side"] == "BUY" else "BUY PUT ") + nm
            else:
                todo = x["side"]
            rows.append({"Stock": x["title"], "What to do": todo, "Price now": x["price"],
                         "Take profit at": x["target"] if x["side"] != "WAIT" else None,
                         "Stop loss at": x["stop"] if x["side"] != "WAIT" else None})
        t = pd.DataFrame(rows)
        try:
            st.dataframe(t, width="stretch", hide_index=True)
        except TypeError:
            st.dataframe(t, use_container_width=True, hide_index=True)


# ------------------------------------------------------------ sidebar
st.sidebar.title("Controls")
symbols_all, source = get_universe()
st.sidebar.caption("Stock list: " + source)
n_intra = st.sidebar.slider("Stocks to check for Intraday", 10, 100, 25)
if st.sidebar.button("🔄 Refresh now"):
    st.cache_data.clear()
    st.rerun()

# ------------------------------------------------------------ data
now = core.now_ist()
is_open = core.market_open(now)
TODAY = now.date()
LIVE, LIVE_MSG, MASTER, spots = None, "", None, {}
if CREDS and is_open:
    with st.spinner("Connecting to Angel One for live prices..."):
        LIVE, LIVE_MSG = get_live()
        MASTER = get_master() if LIVE else None
        if LIVE and MASTER:
            spots = get_spots(LIVE, MASTER, tuple(symbols_all), str(TODAY))
    if not spots:  # something is wrong: go back to delayed prices and log in again next time
        if LIVE and not MASTER:
            LIVE_MSG = "could not download Angel One's instrument list"
        elif LIVE:
            LIVE_MSG = "no live prices came back"
            _live_holder()["sess"] = None
        LIVE, MASTER = None, None
LIVE_ON = bool(LIVE and spots)
with st.spinner("Downloading prices (first time can take a minute)..."):
    try:
        daily = get_daily(tuple(symbols_all))
    except Exception as e:
        daily = {}
        st.error("Could not download prices: %s" % e)
if not daily:
    st.error("No price data. Check your internet connection, then open the menu (top left) and click 'Refresh now'.")
    st.stop()

if LIVE_ON:
    daily = apply_spots(daily, spots)
frac = min(1.0, max(0.1, core.minutes_since_open(now) / 375.0)) if is_open else 1.0
fno = {}
for sym, df in daily.items():
    try:
        a = ind.analyze(df, intraday=False, day_fraction=frac)
    except Exception:
        a = None
    if a:
        a["title"], a["unit"], a["step"] = sym, "stock", strike_step(a["price"])
        fno[sym] = a

special = {}
try:
    idx_data = get_indexes()
except Exception:
    idx_data = {}
for name, _, step in INDEXES:
    if name in idx_data:
        try:
            frame = idx_data[name]
            if LIVE_ON and name == "CRUDE OIL" and spots.get(name):
                frame = rescale_to(frame, spots[name])
            elif LIVE_ON:
                frame = apply_spots({name: frame}, spots)[name]
            a = ind.analyze(frame, intraday=False)
        except Exception:
            a = None
        if a:
            a["title"], a["unit"], a["step"] = name, name.title() if name != "SENSEX" else "Sensex", step
            special[name] = a
fno_all = dict(special)
fno_all.update(fno)

# the most traded stocks (price x volume) are the best for intraday
turnover = {s: float((d["Close"] * d["Volume"]).tail(20).mean()) for s, d in daily.items()}
liquid = tuple(sorted(turnover, key=turnover.get, reverse=True)[:n_intra])
intra = {}
try:
    intra_raw = get_intraday_raw(liquid)
    if LIVE_ON:
        intra_raw = apply_spots(intra_raw, spots)
    for sym, df in intra_raw.items():
        d = df.dropna(subset=["Close"]).copy()
        if len(d) < 40:
            continue
        d.index = d.index.tz_localize(IST) if d.index.tz is None else d.index.tz_convert(IST)
        a = ind.analyze(d, intraday=True)
        if a:
            a["title"], a["unit"], a["step"] = sym, "stock", strike_step(a["price"])
            intra[sym] = a
except Exception as e:
    intra = {}
    st.error("Could not download 15-minute prices: %s" % e)

# ------------------------------------------------------------ header
st.markdown(
    '<div class="hero"><h1>📈 Stock Signals</h1>'
    '<p><span class="chip %s">%s</span><span class="chip %s">%s</span> Updated %s IST · refreshes every %s · practice mode</p></div>'
    % ("chip-open" if is_open else "chip-closed", "MARKET OPEN" if is_open else "MARKET CLOSED",
       "chip-live" if LIVE_ON else "chip-delay", "● LIVE" if LIVE_ON else "15 MIN DELAY",
       now.strftime("%d %b, %H:%M:%S" if LIVE_ON else "%d %b, %H:%M"), REFRESH_TEXT), unsafe_allow_html=True)
if CREDS and is_open and not LIVE_ON:
    st.warning("Live feed is not connected (%s). Showing delayed prices for now. It tries again in a minute." % (LIVE_MSG or "unknown reason"))
if not is_open:
    st.info("Market is closed (9:15 am to 3:30 pm, Monday to Friday). You are seeing the last available data.")

tab_i, tab_f, tab_rules = st.tabs(["⚡ Intraday", "📈 F&O: Call / Put", "ℹ️ How it works"])

with tab_i:
    if (is_open and (core.minutes_since_open(now) < config.NO_TRADE_FIRST_MINUTES
                     or now.time() >= dt.time(*config.LAST_ENTRY))):
        st.warning("Not a good time for new trades (best time is 9:30 am to 2:45 pm).")
    if not intra:
        st.warning("No 15-minute data yet. Click 'Refresh now' in the menu, or try again in a few minutes.")
    else:
        render_mode("intra", intra, "Buy and sell on the same day. Close everything by 3:15 pm.")

with tab_f:
    render_mode("fno", fno_all, "For trades that last a few days. Shows which CALL or PUT option to buy. "
                "The levels are for the stock or index price.", special=special)

with tab_rules:
    st.markdown("""
**What you see**
- 🟢 **Going UP**: buy. The card shows the price to buy at, where to sell for profit, and where to sell to stop the loss.
- 🔴 **Going DOWN**: sell. In F&O, buy a PUT option for these.
- **WAIT**: no clear trade. Do nothing.

**F&O**
- **BUY CALL** = you earn if the price goes UP. **BUY PUT** = you earn if the price goes DOWN.
- The strike number is the one nearest to today's price. Pick the nearest one in your app.
- The profit and exit prices are for the stock or index, not for the option.
- Crude Oil price is worked out from the world price, so it can differ a little from MCX.

**How the bot decides**
It checks 9 things: direction, momentum, strength, volume, breakouts and more. The more of them agree, the higher the
confidence dots. It never trades for you. Always read the news box too.
""")
    price_note = ("Prices are live from Angel One, but the buy/sell signals use the same rules as before."
                  if LIVE_ON else
                  "Prices are about 15 minutes late. Live prices from Angel One show only while the market is open.")
    st.markdown('<div class="notice">⚠️ PRACTICE ONLY. This is a learning tool, not investment advice. '
                + price_note + ' Signals can be wrong. '
                'Never trade money you cannot afford to lose.</div>', unsafe_allow_html=True)
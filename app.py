"""
Stock Signals: Intraday and F&O (Call / Put). Simple, colourful, phone friendly.
Start it with run.bat (Windows). Refreshes automatically every 60 seconds.
PRACTICE / LEARNING ONLY. Not investment advice. No orders are ever placed.
"""
import datetime as dt
import html

import altair as alt
import pandas as pd
import streamlit as st
import yfinance as yf

import config
import core
import indicators as ind

# Optional auto-refresh helper so the page updates automatically without manual reloads
try:
    from streamlit_autorefresh import st_autorefresh
except Exception:
    st_autorefresh = None

IST = core.IST

# Tuple format: (Display name, Yahoo Finance ticker, option strike rounding step)
INDEXES = [
    ("NIFTY 50", "^NSEI", 50),
    ("BANK NIFTY", "^NSEBANK", 100),
    ("SENSEX", "^BSESN", 100),
    ("CRUDE OIL", "CL=F", 50),
]

# Search queries used when fetching news sentiment for indexes
INDEX_NEWS = {
    "NIFTY 50": "NIFTY 50",
    "BANK NIFTY": "BANK NIFTY",
    "SENSEX": "SENSEX",
    "CRUDE OIL": "MCX CRUDE OIL",
}

# Must run before any other st.* display command
st.set_page_config(
    page_title="Stock Signals",
    page_icon="📈",
    layout="wide",
    initial_sidebar_state="collapsed",
)

# [CHANGE 2] Refresh every 60 seconds for fast live intraday & F&O updates
refresh_sec = 60
if st_autorefresh:
    st_autorefresh(interval=refresh_sec * 1000, key="auto_refresh")

# [CHANGE 1] High-contrast CSS: dark #0f172a numbers and clear green/red/amber badges
# (replaces washed-out yellow text so every number is easy to read)
CSS = """
<style>
.block-container{padding-top:1.2rem;max-width:1100px}
.hero{border-radius:20px;padding:20px 22px;background:linear-gradient(120deg,#0f766e,#1d4ed8 55%,#7c3aed);color:#fff;margin-bottom:14px;box-shadow:0 8px 24px rgba(29,78,216,.25)}
.hero h1{margin:0;font-size:25px;color:#fff;padding:0}
.hero p{margin:6px 0 0 0;font-size:13px;opacity:.95}
.chip{display:inline-block;padding:3px 12px;border-radius:999px;font-size:12px;font-weight:700;margin-right:6px}
.chip-open{background:#16a34a;color:#fff}.chip-closed{background:rgba(15,23,42,.65);color:#fff}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(145px,1fr));gap:10px;margin:8px 0 12px 0}
.tile{border-radius:14px;padding:12px 14px;border:1px solid rgba(15,23,42,.14);background:#ffffff;color:#0f172a;border-top:4px solid #0284c7;box-shadow:0 2px 8px rgba(15,23,42,.05)}
.tile.t-up{border-top-color:#16a34a}.tile.t-down{border-top-color:#dc2626}.tile.t-warn{border-top-color:#d97706}.tile.t-buy{border-top-color:#7c3aed}
.tile .lbl{font-size:12px;font-weight:600;color:#475569}.tile .val{font-size:20px;font-weight:800;margin-top:3px;color:#0f172a}
.up{color:#15803d !important;font-weight:800}.down{color:#b91c1c !important;font-weight:800}
h3.sec{margin:22px 0 8px 0;font-size:18px;padding-left:10px;border-left:5px solid #0284c7}
h3.sec-up{border-left-color:#16a34a}h3.sec-down{border-left-color:#dc2626}h3.sec-idx{border-left-color:#d97706}h3.sec-find{border-left-color:#7c3aed}
.card{border-radius:18px;padding:14px 16px;border:1px solid rgba(15,23,42,.14);margin-bottom:6px;background:#ffffff;color:#0f172a;box-shadow:0 3px 10px rgba(15,23,42,.05)}
.card-buy{border-left:6px solid #16a34a;background:linear-gradient(135deg,rgba(22,163,74,.08),#ffffff 65%)}
.card-sell{border-left:6px solid #dc2626;background:linear-gradient(135deg,rgba(220,38,38,.08),#ffffff 65%)}
.card-wait{border-left:6px solid #64748b;background:#f8fafc}
.tag{display:inline-block;padding:3px 11px;border-radius:999px;font-size:12px;font-weight:800;color:#fff}
.tag-buy{background:#15803d}.tag-sell{background:#b91c1c}.tag-wait{background:#475569}
.sym{font-size:20px;font-weight:800;margin:7px 0 2px 0;color:#0f172a}
.row{display:flex;justify-content:space-between;align-items:center;gap:10px;font-size:14px;margin-top:6px;color:#334155}
.row b{font-weight:700;white-space:nowrap;color:#0f172a}
.big{font-size:17px;font-weight:800;color:#0f172a !important;background:#e0f2fe;padding:2px 8px;border-radius:6px}
.dots{font-size:12px;letter-spacing:2px;color:#1e293b;font-weight:700;margin-top:8px}
.muted{color:#475569;font-size:12px;margin-top:8px}
.news{display:inline-block;padding:1px 8px;border-radius:8px;font-size:11px;font-weight:700;margin-left:6px}
.news-positive{background:#dcfce7;color:#14532d}.news-negative{background:#fee2e2;color:#7f1d1d}
.news-neutral,.news-unknown{background:#e2e8f0;color:#1e293b}
.empty{border-radius:16px;padding:18px;border:1px dashed #94a3b8;text-align:center;color:#334155;background:#f8fafc}
.notice{font-size:12px;color:#334155;margin:10px 0}
.verdict{border-radius:18px;padding:16px 18px;margin:10px 0;color:#fff}
.verdict h2{margin:0;font-size:22px;color:#fff;padding:0}
.verdict p{margin:6px 0 0 0;font-size:14px;opacity:.96}
.v-buy{background:linear-gradient(120deg,#15803d,#0d9488)}.v-sell{background:linear-gradient(120deg,#b91c1c,#be185d)}.v-wait{background:linear-gradient(120deg,#475569,#334155)}
.pattern{border-radius:14px;padding:10px 14px;margin:8px 0;font-size:14px;border:1px solid #cbd5e1;background:#f8fafc;color:#0f172a}
.pattern.p-up{border-left:5px solid #16a34a}.pattern.p-down{border-left:5px solid #dc2626}.pattern.p-flat{border-left:5px solid #d97706}
.warnbox{border-radius:12px;padding:10px 14px;background:#fee2e2;color:#7f1d1d;border:1px solid #fca5a5;font-size:13px;font-weight:600;margin:8px 0}
</style>
"""
st.markdown(CSS, unsafe_allow_html=True)


# ------------------------------------------------------------ data loaders (fast cached batching)
@st.cache_data(ttl=86400, show_spinner=False)
def get_universe():
    """Load tradable stock symbols once per day."""
    return core.load_universe()


@st.cache_data(ttl=60, show_spinner=False)
def get_daily(symbols):
    """[CHANGE 2] Fetch daily candles every 60s for base trend/turnover."""
    return core.download(list(symbols), "1y", "1d")


@st.cache_data(ttl=120, show_spinner=False)
def get_news(symbol):
    """Fetch recent news sentiment for a stock or index."""
    return core.news_sentiment(INDEX_NEWS.get(symbol, symbol))


def _yf_one(ticker, period="5d", interval="15m"):
    """[CHANGE 2 & 5] Download intraday candles via yfinance with threading enabled."""
    df = yf.download(
        ticker,
        period=period,
        interval=interval,
        auto_adjust=True,
        progress=False,
        threads=True,
    )
    # Flatten MultiIndex columns if yfinance returns grouped headers
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = df.columns.get_level_values(0)
    return df.dropna(subset=["Close"])


@st.cache_data(ttl=45, show_spinner=False)
def get_indexes():
    """[CHANGE 5] Fetch live 15-minute intraday data for Nifty, Bank Nifty, Sensex & Crude Oil."""
    out = {}
    try:
        # Convert global Crude Oil (USD) into INR using live USD/INR rate
        fx = float(_yf_one("INR=X", period="5d", interval="15m")["Close"].iloc[-1])
    except Exception:
        fx = None

    for name, ticker, _ in INDEXES:
        try:
            df = _yf_one(ticker, period="5d", interval="15m")
        except Exception:
            continue
        if len(df) < 40:
            continue
        df.index = df.index.tz_localize(IST) if df.index.tz is None else df.index.tz_convert(IST)
        if ticker == "CL=F":
            if not fx:
                continue
            df = df.copy()
            df[["Open", "High", "Low", "Close"]] = df[["Open", "High", "Low", "Close"]] * fx
        out[name] = df
    return out


@st.cache_data(ttl=45, show_spinner=False)
def get_intraday(symbols):
    """[CHANGE 2 & 5] Fetch 15-minute intraday candles and run indicator analysis per stock."""
    raw = core.download(list(symbols), "5d", "15m")
    out = {}
    for sym, df in raw.items():
        d = df.dropna(subset=["Close"]).copy()
        if len(d) < 40:
            continue
        d.index = d.index.tz_localize(IST) if d.index.tz is None else d.index.tz_convert(IST)
        a = ind.analyze(d, intraday=True)
        if a:
            a["title"], a["unit"], a["step"] = sym, "stock", strike_step(a["price"])
            out[sym] = a
    return out


# ------------------------------------------------------------ formatting & strike helpers
def strike_step(price):
    """Return the option strike gap based on current price level."""
    for limit, step in [
        (100, 2.5),
        (250, 5),
        (500, 10),
        (1000, 20),
        (2500, 50),
        (5000, 100),
        (1e12, 200),
    ]:
        if price <= limit:
            return step


def strike_text(a):
    """[CHANGE 3] Format nearest strike with CE (Call for BUY) or PE (Put for SELL)."""
    step = a["step"]
    k = round(a["price"] / step) * step
    num = "{:,.1f}".format(k) if step < 5 else "{:,.0f}".format(k)
    return "%s %s" % (num, "CE" if a["side"] == "BUY" else "PE")


def rs(x):
    """Format currency values cleanly."""
    return "Rs {:,.2f}".format(x)


def tile(label, value, cls=""):
    """[CHANGE 1] Render a summary metric tile with dark, legible text."""
    return (
        '<div class="tile %s"><div class="lbl">%s</div><div class="val">%s</div></div>'
        % (cls, html.escape(str(label)), html.escape(str(value)))
    )


def side_cls(side):
    return {"BUY": "buy", "SELL": "sell"}.get(side, "wait")


def dots(a):
    """Render 5-dot signal confidence indicator."""
    n = min(5, abs(a["score"]))
    return "●" * n + "○" * (5 - n)


def tag_text(a, mode):
    """[CHANGE 3] Label cards clearly as BUY CALL or BUY PUT in F&O mode."""
    strong = "STRONG " if abs(a["score"]) >= 5 else ""
    if a["side"] == "WAIT":
        return "WAIT"
    if mode == "fno":
        return strong + ("BUY CALL" if a["side"] == "BUY" else "BUY PUT")
    return strong + ("▲ BUY" if a["side"] == "BUY" else "▼ SELL")


def card_html(sym, a, news_label, mode):
    """Render a single stock or index signal card."""
    s = side_cls(a["side"])
    news = (
        '<span class="news news-%s">news: %s</span>' % (news_label, news_label)
        if news_label
        else ""
    )
    head = (
        '<div class="card card-%s"><span class="tag tag-%s">%s</span>%s<div class="sym">%s</div>'
        % (s, s, tag_text(a, mode), news, html.escape(a["title"]))
    )
    if a["side"] == "WAIT":
        return (
            head
            + '<div class="row"><span>Price now</span><b>%s</b></div><div class="muted">No clear trade right now</div></div>'
            % rs(a["price"])
        )
    if mode == "fno":
        u = a["unit"]
        up = a["side"] == "BUY"
        rows = (
            '<div class="row"><span>Buy this option</span><b class="big">%s</b></div>'
            '<div class="row"><span>%s price now</span><b>%s</b></div>'
            '<div class="row"><span>Take profit when %s %s</span><b class="up">%s</b></div>'
            '<div class="row"><span>Exit if %s %s</span><b class="down">%s</b></div>'
        ) % (
            strike_text(a),
            u.capitalize(),
            rs(a["price"]),
            u,
            "reaches" if up else "falls to",
            rs(a["target"]),
            u,
            "falls to" if up else "rises to",
            rs(a["stop"]),
        )
    else:
        if a["side"] == "BUY":
            l1, l2, l3 = "BUY at", "Sell for profit at", "Sell to stop loss at"
        else:
            l1, l2, l3 = "SELL (short) at", "Buy back for profit at", "Buy back to stop loss at"
        rows = (
            '<div class="row"><span>%s</span><b class="big">%s</b></div>'
            '<div class="row"><span>%s</span><b class="up">%s</b></div>'
            '<div class="row"><span>%s</span><b class="down">%s</b></div>'
        ) % (l1, rs(a["price"]), l2, rs(a["target"]), l3, rs(a["stop"]))
    return head + rows + '<div class="dots">Confidence %s</div></div>' % dots(a)


# [CHANGE 4] Store clicked stock/index in session_state and scroll smoothly to detail panel
def pick_stock(mode, sym):
    st.session_state["%s_sel" % mode] = sym
    st.session_state["scroll_%s" % mode] = True


def scroll_to(anchor):
    """Scroll smoothly to the selected stock/index analysis section."""
    js = (
        'setTimeout(function(){var el=document.getElementById("%s");'
        'if(el){el.scrollIntoView({behavior:"smooth",block:"start"});}},350);' % anchor
    )
    try:
        st.html("<script>%s</script>" % js, unsafe_allow_javascript=True)
    except Exception:
        try:
            import streamlit.components.v1 as components

            components.html(
                "<script>%s</script>"
                % js.replace("document.getElementById", "window.parent.document.getElementById"),
                height=0,
            )
        except Exception:
            pass


PALETTE = {
    "Buy at": "#0284c7",
    "Sell at": "#0284c7",
    "Stop loss": "#dc2626",
    "Target": "#16a34a",
}


def candles(a, label_fmt):
    """Build candlestick chart with entry, stop-loss, target lines, and pattern label."""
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
    color = alt.condition("datum.Open <= datum.Close", alt.value("#16a34a"), alt.value("#dc2626"))
    tip = [
        alt.Tooltip("lbl:O", title="Time"),
        alt.Tooltip("Open:Q", format=".2f"),
        alt.Tooltip("High:Q", format=".2f"),
        alt.Tooltip("Low:Q", format=".2f"),
        alt.Tooltip("Close:Q", format=".2f"),
    ]
    wick = base.mark_rule().encode(
        y=alt.Y("Low:Q", scale=ysc, axis=alt.Axis(title=None, format=".0f")),
        y2=alt.Y2("High:Q"),
        color=color,
        tooltip=tip,
    )
    body = base.mark_bar(width=alt.RelativeBandSize(0.6)).encode(
        y=alt.Y("Open:Q", scale=ysc),
        y2=alt.Y2("Close:Q"),
        color=color,
        tooltip=tip,
    )
    layers = [wick, body]
    if show_lines:
        names = ["Buy at" if a["side"] == "BUY" else "Sell at", "Stop loss", "Target"]
        rl = pd.DataFrame({"name": names, "v": [a["price"], a["stop"], a["target"]]})
        cscale = alt.Scale(domain=names, range=[PALETTE[n] for n in names])
        layers.append(
            alt.Chart(rl)
            .mark_rule(strokeDash=[6, 4], strokeWidth=1.8)
            .encode(
                y=alt.Y("v:Q", scale=ysc),
                color=alt.Color("name:N", scale=cscale, legend=alt.Legend(title=None, orient="bottom")),
            )
        )
    if a.get("pattern"):
        last = d.iloc[[-1]].copy()
        last["t"] = a["pattern"][0]
        col = {1: "#15803d", -1: "#b91c1c", 0: "#b45309"}[a["pattern"][2]]
        layers.append(
            alt.Chart(last)
            .mark_text(align="right", dx=-2, dy=-12, fontWeight="bold", fontSize=13, color=col)
            .encode(x=x, y=alt.Y("High:Q", scale=ysc), text="t:N")
        )
    return alt.layer(*layers).properties(height=340)


def show_cards(items, mode, ncols=3):
    """Display signal cards in a responsive grid with a button to inspect each stock."""
    cols = st.columns(ncols)
    for i, (sym, a) in enumerate(items):
        with cols[i % ncols]:
            st.markdown(card_html(sym, a, get_news(sym)[0], mode), unsafe_allow_html=True)
            st.button(
                "📊 Analyze stock and chart",
                key="%s_open_%s" % (mode, sym),
                on_click=pick_stock,
                args=(mode, sym),
            )


def why_lines(a):
    """Summarize supporting indicator votes and risk cautions."""
    v = a["votes"]
    if a["side"] == "BUY":
        lines = ["🟢 " + t for _, x, t in v if x > 0 and t]
    elif a["side"] == "SELL":
        lines = ["🔴 " + t for _, x, t in v if x < 0 and t]
    else:
        lines = [("🟢 " if x > 0 else "🔴 ") + t for _, x, t in v if x != 0 and t]
    return lines[:6] + ["⚠️ " + c for c in a["cautions"]]


def verdict_box(a, mode):
    """Render top-level Call / Put / Buy / Sell / Wait banner for the selected symbol."""
    if a["side"] == "WAIT":
        return (
            '<div class="verdict v-wait"><h2>⏸ WAIT</h2>'
            "<p>No clear trade right now. Waiting is also a decision.</p></div>"
        )
    up = a["side"] == "BUY"
    if mode == "fno":
        h = "▲ Going UP: BUY CALL option" if up else "▼ Going DOWN: BUY PUT option"
        p = (
            "Buy the CALL option shown below. It earns money when the price goes up."
            if up
            else "Buy the PUT option shown below. It earns money when the price goes down."
        )
    else:
        h = "▲ Going UP: BUY" if up else "▼ Going DOWN: SELL"
        p = (
            "Buy now, sell at the profit price. Sell everything by 3:15 pm."
            if up
            else "If you hold this stock, sell it. Short selling is risky for beginners. Close by 3:15 pm."
        )
    return '<div class="verdict v-%s"><h2>%s</h2><p>%s</p></div>' % (
        "buy" if up else "sell",
        h,
        p,
    )


def _rank_key(item):
    """[CHANGE 4] Sort active BUY/SELL signals ahead of WAIT signals by signal strength."""
    _, a = item
    active = 1 if a["side"] in ("BUY", "SELL") else 0
    return (active, abs(a.get("score", 0)))


def render_mode(mode, results, intro, special=None):
    """[CHANGE 3 & 4] Render live-ranked cards, click-to-inspect analysis panel, chart, and table."""
    st.caption(intro)
    special = special or {}
    stocks = {k: v for k, v in results.items() if k not in special}

    # Re-rank dynamically as live prices and indicator scores update
    ranked = sorted(stocks.items(), key=_rank_key, reverse=True)
    ups = sorted([(s, a) for s, a in stocks.items() if a["side"] == "BUY"], key=_rank_key, reverse=True)
    downs = sorted([(s, a) for s, a in stocks.items() if a["side"] == "SELL"], key=_rank_key, reverse=True)

    up_word, down_word = ("BUY CALL", "BUY PUT") if mode == "fno" else ("Going up", "Going down")
    st.markdown(
        '<div class="tiles">%s%s%s%s</div>'
        % (
            tile("Stocks checked", str(len(stocks))),
            tile(up_word, str(len(ups)), "t-up"),
            tile(down_word, str(len(downs)), "t-down"),
            tile("Not clear", str(len(stocks) - len(ups) - len(downs)), "t-warn"),
        ),
        unsafe_allow_html=True,
    )

    if special:
        st.markdown(
            '<h3 class="sec sec-idx">🏦 Markets: Nifty, Bank Nifty, Sensex, Crude Oil</h3>',
            unsafe_allow_html=True,
        )
        ranked_special = sorted(special.items(), key=_rank_key, reverse=True)
        show_cards(ranked_special, mode, ncols=2)

    if mode == "fno":
        t_up, t_down = "🟢 BUY CALL: stocks going UP", "🔴 BUY PUT: stocks going DOWN"
    else:
        t_up, t_down = "🟢 Going UP: BUY", "🔴 Going DOWN: SELL"

    st.markdown('<h3 class="sec sec-up">%s</h3>' % t_up, unsafe_allow_html=True)
    if not ups:
        st.markdown(
            '<div class="empty"><b>Nothing to buy right now.</b><br>That is normal. Data updates automatically.</div>',
            unsafe_allow_html=True,
        )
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

    # Detail section: updates whenever a card button is clicked or dropdown selection changes
    st.markdown(
        '<div id="detail-%s" style="scroll-margin-top:70px"></div><h3 class="sec sec-find">🔎 Analysis and chart</h3>'
        % mode,
        unsafe_allow_html=True,
    )
    options = list(special.keys()) + [s for s, _ in ranked]
    key = "%s_sel" % mode
    if key in st.session_state and st.session_state[key] not in options:
        del st.session_state[key]
    pick = st.selectbox("Search or choose a stock / index", options, key=key)
    if st.session_state.pop("scroll_%s" % mode, False):
        scroll_to("detail-%s" % mode)

    a = results[pick]
    label, heads = get_news(pick)
    chg = a["change_pct"]
    st.markdown(
        '<span class="sym">%s</span> &nbsp; <b>%s</b> &nbsp; <b class="%s">%+.2f%%</b>'
        '<span class="news news-%s">news: %s</span>'
        % (html.escape(a["title"]), rs(a["price"]), "up" if chg >= 0 else "down", chg, label, label),
        unsafe_allow_html=True,
    )
    st.markdown(verdict_box(a, mode), unsafe_allow_html=True)
    if label == "negative" and a["side"] == "BUY":
        st.markdown(
            '<div class="warnbox">⚠️ The chart says BUY but the news is negative. Read the headlines below first.</div>',
            unsafe_allow_html=True,
        )

    if a["side"] != "WAIT":
        up = a["side"] == "BUY"
        if mode == "fno":
            u = a["unit"]
            tiles = (
                tile("Buy this option", strike_text(a), "t-buy"),
                tile("%s price now" % u.capitalize(), rs(a["price"])),
                tile("Take profit at", rs(a["target"]), "t-up"),
                tile("Exit (stop loss) at", rs(a["stop"]), "t-down"),
            )
        else:
            l1, l2, l3 = (
                ("BUY at", "Sell for profit at", "Sell to stop loss at")
                if up
                else ("SELL (short) at", "Buy back for profit at", "Buy back to stop loss at")
            )
            tiles = (
                tile(l1, rs(a["price"]), "t-buy"),
                tile(l2, rs(a["target"]), "t-up"),
                tile(l3, rs(a["stop"]), "t-down"),
            )
        st.markdown('<div class="tiles">%s</div>' % "".join(tiles), unsafe_allow_html=True)
        if mode == "fno":
            st.caption(
                "The prices above are for the %s, not for the option. Free feeds do not include live option premiums. "
                "Pick the nearest strike in your trading app for the current expiry." % a["unit"]
            )

    pat = a.get("pattern")
    if pat:
        cls = {1: "p-up", -1: "p-down", 0: "p-flat"}[pat[2]]
        st.markdown(
            '<div class="pattern %s">📐 <b>Pattern: %s</b><br>%s</div>' % (cls, pat[0], pat[1]),
            unsafe_allow_html=True,
        )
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
        with st.expander("📰 Latest news", expanded=True):
            for h in heads[:6]:
                st.write("• " + h)

    with st.expander("All stocks & indexes (live table)"):
        rows = []
        for sy, x in list(special.items()) + ranked:
            if x["side"] == "WAIT":
                todo = "WAIT"
            elif mode == "fno":
                todo = "BUY CALL " + strike_text(x) if x["side"] == "BUY" else "BUY PUT " + strike_text(x)
            else:
                todo = x["side"]
            rows.append(
                {
                    "Stock": x["title"],
                    "What to do": todo,
                    "Price now": round(float(x["price"]), 2),
                    "Change %": round(float(x["change_pct"]), 2),
                    "Take profit at": round(float(x["target"]), 2) if x["side"] != "WAIT" else None,
                    "Stop loss at": round(float(x["stop"]), 2) if x["side"] != "WAIT" else None,
                }
            )
        t = pd.DataFrame(rows)
        try:
            st.dataframe(t, width="stretch", hide_index=True)
        except TypeError:
            st.dataframe(t, use_container_width=True, hide_index=True)


# ------------------------------------------------------------ sidebar controls
st.sidebar.title("Controls")
symbols_all, source = get_universe()
st.sidebar.caption("Stock list: " + source)
n_intra = st.sidebar.slider("Stocks to check for Intraday", 10, 100, 40)

# [CHANGE 2] Clear cached market data immediately when user clicks "Refresh now"
if st.sidebar.button("Refresh now"):
    st.cache_data.clear()
    st.rerun()

# ------------------------------------------------------------ market data & live signal calculation
now = core.now_ist()
is_open = core.market_open(now)
with st.spinner("Loading latest market data..."):
    try:
        daily = get_daily(tuple(symbols_all))
    except Exception as e:
        daily = {}
        st.error("Could not download prices: %s" % e)
if not daily:
    st.error("No price data. Check your internet connection, then click 'Refresh now'.")
    st.stop()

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

# [CHANGE 5] Analyze Nifty, Bank Nifty, Sensex & Crude Oil on live 15-minute intraday candles
special = {}
try:
    idx_data = get_indexes()
except Exception:
    idx_data = {}
for name, _, step in INDEXES:
    if name in idx_data:
        try:
            a = ind.analyze(idx_data[name], intraday=True)
        except Exception:
            a = None
        if a:
            a["title"], a["unit"], a["step"] = (
                name,
                name.title() if name != "SENSEX" else "Sensex",
                step,
            )
            special[name] = a

# Pick most liquid stocks by turnover for fast intraday scanning
turnover = {s: float((d["Close"] * d["Volume"]).tail(20).mean()) for s, d in daily.items()}
liquid = tuple(sorted(turnover, key=turnover.get, reverse=True)[:n_intra])
try:
    intra = get_intraday(liquid)
except Exception as e:
    intra = {}
    st.error("Could not download 15-minute prices: %s" % e)

# [CHANGE 5] Combine indexes + daily F&O + live intraday stock signals so F&O updates live intraday
fno_all = dict(special)
fno_all.update(fno)
fno_all.update(intra)

# ------------------------------------------------------------ header & tabs
st.markdown(
    '<div class="hero"><h1>📈 Stock Signals</h1>'
    '<p><span class="chip %s">%s</span> Updated %s IST · refreshes every %d sec · practice mode</p></div>'
    % (
        "chip-open" if is_open else "chip-closed",
        "MARKET OPEN" if is_open else "MARKET CLOSED",
        now.strftime("%d %b, %H:%M"),
        refresh_sec,
    ),
    unsafe_allow_html=True,
)
if not is_open:
    st.info("Market is closed (9:15 am to 3:30 pm, Monday to Friday). Showing the latest available market data.")

tab_i, tab_f, tab_rules = st.tabs(["⚡ Intraday", "📈 F&O: Call / Put", "ℹ️ How it works"])

with tab_i:
    if (
        is_open
        and (
            core.minutes_since_open(now) < config.NO_TRADE_FIRST_MINUTES
            or now.time() >= dt.time(*config.LAST_ENTRY)
        )
    ):
        st.warning("Not a good time for new trades (best window is 9:30 am to 2:45 pm).")
    if not intra:
        st.warning("No 15-minute data yet. Click 'Refresh now' in the sidebar or try again shortly.")
    else:
        render_mode("intra", intra, "Buy and sell on the same day. Close everything by 3:15 pm.")

with tab_f:
    render_mode(
        "fno",
        fno_all,
        "Live intraday Call / Put strike signals for Nifty, Bank Nifty, Sensex, Crude Oil, and stocks.",
        special=special,
    )

with tab_rules:
    st.markdown(
        """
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
It checks direction, momentum, strength, volume, breakouts, and chart patterns. The more of them agree, the higher the
confidence dots. It never trades for you. Always read the news box too.
"""
    )
    st.markdown(
        '<div class="notice">⚠️ PRACTICE ONLY. This is a learning tool, not investment advice. '
        "Free prices can be delayed. Signals can be wrong. Never trade money you cannot afford to lose.</div>",
        unsafe_allow_html=True,
    )
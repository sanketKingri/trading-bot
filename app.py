"""
Stock Signals: Intraday and F&O (Call / Put). Simple, colourful, phone friendly.
Start it with run.bat (Windows). Refreshes automatically every 60 seconds.
PRACTICE / LEARNING ONLY. Not investment advice. No orders are ever placed.
"""
from concurrent.futures import ThreadPoolExecutor, as_completed
import datetime as dt
import html
import json
from pathlib import Path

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

IST = core.IST
REQ_FILE = Path(core.BASE) / "requirements_state.json"

INDEXES = [
    ("NIFTY 50", "^NSEI", 50),
    ("BANK NIFTY", "^NSEBANK", 100),
    ("SENSEX", "^BSESN", 100),
    ("CRUDE OIL", "CL=F", 50),
]

INDEX_NEWS = {
    "NIFTY 50": "NIFTY 50",
    "BANK NIFTY": "BANK NIFTY",
    "SENSEX": "SENSEX",
    "CRUDE OIL": "MCX CRUDE OIL",
}

PILLAR_MAP = {
    "EMA Stack (9/21/50)": "Trend",
    "VWAP Control": "Trend",
    "50-EMA Control": "Trend",
    "Supertrend (10, 3)": "Trend",
    "Ichimoku Cloud": "Trend",
    "MACD (12, 26, 9)": "Momentum",
    "RSI (14)": "Momentum",
    "StochRSI (14, 3, 3)": "Momentum",
    "ADX Trend Strength": "Strength & Vol",
    "Bollinger Bands": "Strength & Vol",
    "ORB / Range Breakout": "Participation",
    "20-Bar Breakout": "Participation",
    "Volume & Candle": "Participation",
    "OBV Money Flow": "Participation",
}

st.set_page_config(
    page_title="Stock Signals",
    page_icon="📈",
    layout="wide",
    initial_sidebar_state="collapsed",
)

refresh_sec = 60
if st_autorefresh:
    st_autorefresh(interval=refresh_sec * 1000, key="auto_refresh")

CSS = """
<style>
.block-container{padding-top:1.1rem;padding-bottom:2rem;max-width:1160px}
.hero{border-radius:20px;padding:20px 22px;background:linear-gradient(125deg,#0f766e 0%,#1d4ed8 52%,#6d28d9 100%);color:#fff;margin-bottom:14px;box-shadow:0 10px 26px rgba(29,78,216,.22)}
.hero h1{margin:0;font-size:26px;font-weight:800;color:#fff;padding:0;letter-spacing:-0.01em}
.hero p{margin:7px 0 0 0;font-size:13px;opacity:.96}
.chip{display:inline-block;padding:3px 12px;border-radius:999px;font-size:12px;font-weight:700;margin-right:6px}
.chip-open{background:#16a34a;color:#fff}.chip-closed{background:rgba(15,23,42,.65);color:#fff}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(145px,1fr));gap:10px;margin:10px 0 14px 0}
.tile{border-radius:15px;padding:13px 15px;border:1px solid rgba(15,23,42,.12);background:#ffffff;color:#0f172a;border-top:4px solid #0284c7;box-shadow:0 3px 10px rgba(15,23,42,.05)}
.tile.t-up{border-top-color:#16a34a}.tile.t-down{border-top-color:#dc2626}.tile.t-warn{border-top-color:#d97706}.tile.t-buy{border-top-color:#7c3aed}
.tile .lbl{font-size:12px;font-weight:600;color:#475569}.tile .val{font-size:21px;font-weight:800;margin-top:3px;color:#0f172a}
.up{color:#15803d !important;font-weight:800}.down{color:#b91c1c !important;font-weight:800}
h3.sec{margin:24px 0 10px 0;font-size:18px;font-weight:800;padding-left:11px;border-left:5px solid #0284c7}
h3.sec-up{border-left-color:#16a34a}h3.sec-down{border-left-color:#dc2626}h3.sec-idx{border-left-color:#d97706}h3.sec-find{border-left-color:#7c3aed}
.card{border-radius:18px;padding:15px 17px;border:1px solid rgba(15,23,42,.12);margin-bottom:8px;background:#ffffff;color:#0f172a;box-shadow:0 4px 12px rgba(15,23,42,.05);transition:transform .12s ease}
.card:hover{transform:translateY(-2px)}
.card-buy{border-left:6px solid #16a34a;background:linear-gradient(145deg,rgba(22,163,74,.07),#ffffff 60%)}
.card-sell{border-left:6px solid #dc2626;background:linear-gradient(145deg,rgba(220,38,38,.07),#ffffff 60%)}
.card-wait{border-left:6px solid #64748b;background:#f8fafc}
.tag{display:inline-block;padding:3px 11px;border-radius:999px;font-size:11px;font-weight:800;color:#fff;letter-spacing:.02em}
.tag-buy{background:#15803d}.tag-sell{background:#b91c1c}.tag-wait{background:#475569}
.sym{font-size:19px;font-weight:800;margin:8px 0 4px 0;color:#0f172a}
.row{display:flex;justify-content:space-between;align-items:center;gap:10px;font-size:13.5px;margin-top:6px;color:#334155}
.row b{font-weight:700;text-align:right;color:#0f172a}
.big{font-size:14px;font-weight:800;color:#0f172a !important;background:#e0f2fe;padding:2px 8px;border-radius:7px}
.dots{font-size:12px;letter-spacing:2px;color:#1e293b;font-weight:700;margin-top:9px}
.muted{color:#475569;font-size:12px;margin-top:8px}
.news{display:inline-block;padding:1px 8px;border-radius:8px;font-size:11px;font-weight:700;margin-left:6px}
.news-positive{background:#dcfce7;color:#14532d}.news-negative{background:#fee2e2;color:#7f1d1d}
.news-neutral,.news-unknown{background:#e2e8f0;color:#1e293b}
.empty{border-radius:16px;padding:18px;border:1px dashed #94a3b8;text-align:center;color:#334155;background:#f8fafc}
.notice{font-size:12px;color:#334155;margin:10px 0}
.verdict{border-radius:18px;padding:16px 18px;margin:10px 0;color:#fff}
.verdict h2{margin:0;font-size:21px;color:#fff;padding:0}
.verdict p{margin:6px 0 0 0;font-size:13.5px;opacity:.96}
.v-buy{background:linear-gradient(120deg,#15803d,#0d9488)}.v-sell{background:linear-gradient(120deg,#b91c1c,#be185d)}.v-wait{background:linear-gradient(120deg,#475569,#334155)}
.pattern{border-radius:14px;padding:11px 14px;margin:8px 0;font-size:13.5px;border:1px solid #cbd5e1;background:#f8fafc;color:#0f172a}
.pattern.p-up{border-left:5px solid #16a34a}.pattern.p-down{border-left:5px solid #dc2626}.pattern.p-flat{border-left:5px solid #d97706}
.warnbox{border-radius:12px;padding:10px 14px;background:#fee2e2;color:#7f1d1d;border:1px solid #fca5a5;font-size:13px;font-weight:600;margin:8px 0}
.setup-box{border-radius:16px;padding:14px 16px;background:#ffffff;border:1px solid #e2e8f0;box-shadow:0 3px 10px rgba(15,23,42,.05);margin-bottom:10px;color:#0f172a}
.setup-top{display:flex;justify-content:space-between;align-items:center;gap:8px;margin-bottom:6px}
.setup-title{font-size:16px;font-weight:800;color:#0f172a}
.setup-pill{font-size:11px;font-weight:800;padding:3px 9px;border-radius:999px;background:#eff6ff;color:#1d4ed8;border:1px solid #bfdbfe}
.setup-line{font-size:13px;color:#334155;margin-top:4px}
.setup-line b{color:#0f172a}
</style>
"""
st.markdown(CSS, unsafe_allow_html=True)


def load_req_state() -> dict:
    default_data = {
        "updated_at": core.now_ist().isoformat(timespec="seconds"),
        "requirements": [
            {
                "id": 1,
                "added_at": core.now_ist().isoformat(timespec="seconds"),
                "text": "Update app.py without changing existing structure, tabs, indexes, or indicators.",
            },
            {
                "id": 2,
                "added_at": core.now_ist().isoformat(timespec="seconds"),
                "text": "Support intraday and all stocks, plus F&O Call/Put buy & sell Top-N setups.",
            },
            {
                "id": 3,
                "added_at": core.now_ist().isoformat(timespec="seconds"),
                "text": "Show 3 nearby CE and PE strikes per symbol plus day vs. longer-term trade guidance, levels, and improvement notes.",
            },
            {
                "id": 4,
                "added_at": core.now_ist().isoformat(timespec="seconds"),
                "text": "Load all stocks fast, move Refresh button to top-right, and make Top F&O setups clean, clear, and attractive.",
            },
            {
                "id": 5,
                "added_at": core.now_ist().isoformat(timespec="seconds"),
                "text": "Add 4-pillar confluence, higher-timeframe trend check, quick setup/score filters, practice risk sizing, and a backtest check.",
            },
        ],
        "settings": {
            "top_n": 6,
            "strict_fno_rules": True,
            "practice_capital": 200000.0,
            "practice_risk_pct": 1.0,
            "min_abs_score": 0,
        },
    }
    if not REQ_FILE.exists():
        REQ_FILE.write_text(json.dumps(default_data, indent=2), encoding="utf-8")
        return default_data
    try:
        data = json.loads(REQ_FILE.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return default_data
        data.setdefault("requirements", default_data["requirements"])
        data.setdefault("settings", {})
        for k, v in default_data["settings"].items():
            data["settings"].setdefault(k, v)
        return data
    except Exception:
        return default_data


def save_req_state(data: dict) -> dict:
    data["updated_at"] = core.now_ist().isoformat(timespec="seconds")
    REQ_FILE.write_text(json.dumps(data, indent=2), encoding="utf-8")
    return data


def add_requirement(data: dict, text: str) -> dict:
    clean = " ".join(text.strip().split())
    if not clean:
        return data
    seen = {r.get("text", "").lower() for r in data.get("requirements", [])}
    if clean.lower() not in seen:
        next_id = max([r.get("id", 0) for r in data.get("requirements", [])] or [0]) + 1
        data["requirements"].append(
            {
                "id": next_id,
                "added_at": core.now_ist().isoformat(timespec="seconds"),
                "text": clean,
            }
        )
    return save_req_state(data)


if "req_data" not in st.session_state:
    st.session_state.req_data = load_req_state()


@st.cache_data(ttl=86400, show_spinner=False)
def get_universe():
    return core.load_universe()


def _download_chunk(chunk, period, interval):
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
    return core._split(df, chunk)


@st.cache_data(ttl=90, show_spinner=False)
def get_fast_batch(symbols, period, interval, chunk_size=60):
    result = {}
    syms = list(symbols)
    chunks = [syms[i : i + chunk_size] for i in range(0, len(syms), chunk_size)]
    if not chunks:
        return result
    max_workers = min(8, len(chunks))
    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        futures = [pool.submit(_download_chunk, ch, period, interval) for ch in chunks]
        for fut in as_completed(futures):
            try:
                part = fut.result()
                if part:
                    result.update(part)
            except Exception:
                continue
    return result


@st.cache_data(ttl=120, show_spinner=False)
def get_news(symbol):
    return core.news_sentiment(INDEX_NEWS.get(symbol, symbol))


def _yf_one(ticker, period="5d", interval="15m"):
    df = yf.download(
        ticker,
        period=period,
        interval=interval,
        auto_adjust=True,
        progress=False,
        threads=True,
    )
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = df.columns.get_level_values(0)
    return df.dropna(subset=["Close"])


@st.cache_data(ttl=45, show_spinner=False)
def get_indexes():
    out = {}
    try:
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


@st.cache_data(ttl=60, show_spinner=False)
def get_intraday_map(symbols):
    raw = get_fast_batch(symbols, "5d", "15m", chunk_size=60)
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


def strike_step(price):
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


def _fmt_strike(k, step):
    return "{:,.1f}".format(k) if step < 5 else "{:,.0f}".format(k)


def nearby_3_strikes(a: dict) -> dict:
    price = float(a["price"])
    step = float(a.get("step") or strike_step(price))
    atm = round(price / step) * step
    strikes = [atm - step, atm, atm + step]
    labels = ["ATM-1", "ATM", "ATM+1"]
    ce_list = [f"{_fmt_strike(k, step)} CE ({lbl})" for k, lbl in zip(strikes, labels)]
    pe_list = [f"{_fmt_strike(k, step)} PE ({lbl})" for k, lbl in zip(strikes, labels)]
    return {
        "atm": _fmt_strike(atm, step),
        "ce_3": ce_list,
        "pe_3": pe_list,
        "ce_short": ", ".join(f"{_fmt_strike(k, step)} CE" for k in strikes),
        "pe_short": ", ".join(f"{_fmt_strike(k, step)} PE" for k in strikes),
    }


def strike_text(a, kind=None):
    step = a["step"]
    k = round(a["price"] / step) * step
    num = _fmt_strike(k, step)
    if kind in ("BUY CALL", "SELL CALL"):
        suffix = "CE"
    elif kind in ("BUY PUT", "SELL PUT"):
        suffix = "PE"
    else:
        suffix = "CE" if a["side"] == "BUY" else "PE"
    return "%s %s" % (num, suffix)


def compute_pillars(a: dict) -> dict:
    """Group indicator votes into Trend, Momentum, Strength & Vol, and Participation pillars."""
    pillars = {
        "Trend": 0,
        "Momentum": 0,
        "Strength & Vol": 0,
        "Participation": 0,
    }
    for item in a.get("votes", []):
        if isinstance(item, dict):
            name = item.get("strategy", "")
            val = int(item.get("vote", 0))
        else:
            name, val, _ = item
        p = PILLAR_MAP.get(name, "Trend")
        pillars[p] += val
    aligned = sum(1 for v in pillars.values() if v != 0)
    summary = " · ".join(f"{k}:{v:+d}" for k, v in pillars.items())
    return {"pillars": pillars, "pillars_aligned": aligned, "pillar_summary": summary}


def enrich_fno_setup(a: dict, strict_rules: bool = True, daily_ref: dict | None = None) -> dict:
    out = dict(a)
    score = int(a.get("score", 0))
    adx_val = float(a.get("adx", 0.0))
    rel_vol = float(a.get("rel_vol", 1.0))
    rr = float(a.get("risk_reward", 0.0))
    out.update(nearby_3_strikes(a))
    out.update(compute_pillars(a))

    # Higher-timeframe alignment check (when daily data is available)
    htf_side = daily_ref.get("side") if daily_ref else None
    htf_score = int(daily_ref.get("score", 0)) if daily_ref else 0
    htf_conflict = False
    if htf_side in ("BUY", "SELL") and a.get("side") in ("BUY", "SELL") and htf_side != a.get("side"):
        htf_conflict = True
        out["cautions"] = list(a.get("cautions", [])) + [
            f"Daily trend is {htf_side} (score {htf_score:+d}) — counter-daily trade"
        ]
    out["htf_bias"] = f"{htf_side or 'N/A'} ({htf_score:+d})" if daily_ref else "N/A"
    out["htf_conflict"] = htf_conflict

    strong_bull = (
        score >= 6
        and adx_val >= max(18.0, float(config.ADX_TREND_MIN))
        and (not strict_rules or (rel_vol >= 1.05 and out["pillars"]["Trend"] >= 1 and not htf_conflict))
    )
    strong_bear = (
        score <= -6
        and adx_val >= max(18.0, float(config.ADX_TREND_MIN))
        and (not strict_rules or (rel_vol >= 1.05 and out["pillars"]["Trend"] <= -1 and not htf_conflict))
    )

    if a.get("side") == "BUY" and strong_bull:
        out["fno_setup"] = "BUY CALL"
        out["fno_strike"] = strike_text(a, "BUY CALL")
        out["fno_rule_note"] = f"Score {score:+d} · ADX {adx_val:.1f} · Vol {rel_vol:.2f}x · R:R {rr:.1f} · {out['pillar_summary']}"
    elif a.get("side") == "SELL" and strong_bear:
        out["fno_setup"] = "BUY PUT"
        out["fno_strike"] = strike_text(a, "BUY PUT")
        out["fno_rule_note"] = f"Score {score:+d} · ADX {adx_val:.1f} · Vol {rel_vol:.2f}x · R:R {rr:.1f} · {out['pillar_summary']}"
    elif adx_val < float(config.ADX_TREND_MIN) and abs(score) <= 3:
        if score <= -2:
            out["fno_setup"] = "SELL CALL"
            out["fno_strike"] = strike_text(a, "SELL CALL")
            out["fno_rule_note"] = f"Range resistance · ADX {adx_val:.1f} · Score {score:+d}"
        elif score >= 2:
            out["fno_setup"] = "SELL PUT"
            out["fno_strike"] = strike_text(a, "SELL PUT")
            out["fno_rule_note"] = f"Range support · ADX {adx_val:.1f} · Score {score:+d}"
        else:
            out["fno_setup"] = "WAIT"
            out["fno_strike"] = "-"
            out["fno_rule_note"] = f"Sideways / neutral · ADX {adx_val:.1f} · Score {score:+d}"
    else:
        out["fno_setup"] = "WAIT"
        out["fno_strike"] = "-"
        reason_tag = "Counter-daily filter" if htf_conflict else "Awaiting stronger confirmation"
        out["fno_rule_note"] = f"{reason_tag} · Score {score:+d} · ADX {adx_val:.1f}"

    is_intra = bool(a.get("is_intraday", False))
    if out["fno_setup"] in ("BUY CALL", "BUY PUT") and abs(score) >= 6 and adx_val >= 22 and not htf_conflict:
        out["best_horizon"] = "Day + Swing / Monthly F&O" if not is_intra else "Intraday (Day Trade)"
    elif out["fno_setup"] in ("BUY CALL", "BUY PUT"):
        out["best_horizon"] = "Intraday (Day Trade)"
    elif out["fno_setup"] in ("SELL CALL", "SELL PUT"):
        out["best_horizon"] = "Range / Short-Term Watch"
    else:
        out["best_horizon"] = "Wait / Long-Term Delivery Only"

    out["till_when"] = (
        f"Before {config.SQUARE_OFF[0]:02d}:{config.SQUARE_OFF[1]:02d} IST today"
        if is_intra
        else "Daily close / Monthly expiry review"
    )
    out["points_summary"] = (
        f"Entry {rs(a['price'])} · SL {rs(a['stop'])} · T1 {rs(a['target'])} · T2 {rs(a.get('target2'))}"
    )
    return out


def run_quick_backtest(df: pd.DataFrame, intraday: bool = False) -> dict:
    """Lightweight historical rule check on recent bars using config SL/T1/cost rules."""
    d = df.dropna(subset=["Open", "High", "Low", "Close"]).copy()
    d = d[~d.index.duplicated(keep="last")].sort_index()
    if len(d) < 60:
        return {"trades": 0, "win_rate": 0.0, "total_return_pct": 0.0, "max_dd_pct": 0.0}

    step_n = 1 if intraday else 1
    start_idx = max(45, len(d) - (140 if intraday else 180))
    trades = []
    in_trade = None
    cost_pct = float(getattr(config, "COST_PCT_PER_SIDE", 0.0005)) * 2.0

    for i in range(start_idx, len(d) - 1, step_n):
        bar = d.iloc[i]
        px = float(bar["Close"])
        hi = float(bar["High"])
        lo = float(bar["Low"])

        if in_trade is not None:
            side, entry, sl, t1, held = (
                in_trade["side"],
                in_trade["entry"],
                in_trade["sl"],
                in_trade["t1"],
                in_trade["held"] + 1,
            )
            exit_px = None
            if side == "BUY":
                if lo <= sl:
                    exit_px = sl
                elif hi >= t1:
                    exit_px = t1
            else:
                if hi >= sl:
                    exit_px = sl
                elif lo <= t1:
                    exit_px = t1

            max_hold = 12 if intraday else 10
            if exit_px is None and held >= max_hold:
                exit_px = px

            if exit_px is not None:
                ret = ((exit_px - entry) / entry if side == "BUY" else (entry - exit_px) / entry) - cost_pct
                trades.append(ret)
                in_trade = None
            else:
                in_trade["held"] = held
            continue

        snap = ind.analyze(d.iloc[: i + 1], intraday=intraday)
        if snap and snap["side"] in ("BUY", "SELL") and abs(snap["score"]) >= 5 and snap["adx"] >= 18:
            in_trade = {
                "side": snap["side"],
                "entry": float(snap["price"]),
                "sl": float(snap["stop"]),
                "t1": float(snap["target"]),
                "held": 0,
            }

    if not trades:
        return {"trades": 0, "win_rate": 0.0, "total_return_pct": 0.0, "max_dd_pct": 0.0}

    wins = sum(1 for r in trades if r > 0)
    equity = 1.0
    peak = 1.0
    max_dd = 0.0
    for r in trades:
        equity *= max(0.05, 1.0 + r)
        peak = max(peak, equity)
        dd = (peak - equity) / peak
        max_dd = max(max_dd, dd)

    return {
        "trades": len(trades),
        "win_rate": round(100.0 * wins / len(trades), 1),
        "total_return_pct": round((equity - 1.0) * 100.0, 2),
        "max_dd_pct": round(max_dd * 100.0, 2),
    }


def rs(x):
    if x is None or pd.isna(x):
        return "-"
    return "Rs {:,.2f}".format(float(x))


def tile(label, value, cls=""):
    return (
        '<div class="tile %s"><div class="lbl">%s</div><div class="val">%s</div></div>'
        % (cls, html.escape(str(label)), html.escape(str(value)))
    )


def side_cls(side):
    return {"BUY": "buy", "SELL": "sell"}.get(side, "wait")


def dots(a):
    n = min(5, abs(a["score"]))
    return "●" * n + "○" * (5 - n)


def tag_text(a, mode):
    strong = "STRONG " if abs(a["score"]) >= 5 else ""
    if mode == "fno":
        setup = a.get("fno_setup", "WAIT")
        if setup != "WAIT":
            return setup
        if a["side"] == "WAIT":
            return "WAIT"
        return strong + ("BUY CALL" if a["side"] == "BUY" else "BUY PUT")
    if a["side"] == "WAIT":
        return "WAIT"
    return strong + ("▲ BUY" if a["side"] == "BUY" else "▼ SELL")


def card_html(sym, a, news_label, mode):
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
    if a["side"] == "WAIT" and a.get("fno_setup", "WAIT") == "WAIT":
        return (
            head
            + '<div class="row"><span>Price now</span><b>%s</b></div><div class="muted">No clear trade right now</div></div>'
            % rs(a["price"])
        )
    if mode == "fno":
        u = a["unit"]
        setup = a.get("fno_setup") or ("BUY CALL" if a["side"] == "BUY" else "BUY PUT")
        up = setup in ("BUY CALL", "SELL PUT")
        opt_label = setup if setup != "WAIT" else ("BUY CALL" if a["side"] == "BUY" else "BUY PUT")
        opt_strike = a.get("fno_strike") if a.get("fno_strike") not in (None, "-", "") else strike_text(a, opt_label)
        rows = (
            '<div class="row"><span>%s</span><b class="big">%s</b></div>'
            '<div class="row"><span>3 CE</span><b>%s</b></div>'
            '<div class="row"><span>3 PE</span><b>%s</b></div>'
            '<div class="row"><span>%s price now</span><b>%s</b></div>'
            '<div class="row"><span>Take profit when %s %s</span><b class="up">%s</b></div>'
            '<div class="row"><span>Exit if %s %s</span><b class="down">%s</b></div>'
        ) % (
            html.escape(opt_label),
            html.escape(opt_strike),
            html.escape(a.get("ce_short", "-")),
            html.escape(a.get("pe_short", "-")),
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


def pick_stock(mode, sym):
    st.session_state["%s_sel" % mode] = sym
    st.session_state["scroll_%s" % mode] = True


def scroll_to(anchor):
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


def render_clean_setup_list(title_text, items, mode, top_n):
    st.markdown(f"#### {title_text}")
    if not items:
        st.caption("No matching setups right now.")
        return
    for sym, a in items[:top_n]:
        setup = a.get("fno_setup", "WAIT")
        strikes_line = a.get("ce_short", "-") if "CALL" in setup else a.get("pe_short", "-")
        st.markdown(
            f'<div class="setup-box">'
            f'<div class="setup-top"><span class="setup-title">{html.escape(a["title"])}</span>'
            f'<span class="setup-pill">{html.escape(setup)} · Score {int(a.get("score", 0)):+d}</span></div>'
            f'<div class="setup-line"><b>3 Strikes:</b> {html.escape(strikes_line)}</div>'
            f'<div class="setup-line"><b>Fit & Till:</b> {html.escape(a.get("best_horizon", "-"))} · {html.escape(a.get("till_when", "-"))}</div>'
            f'<div class="setup-line"><b>Points:</b> {html.escape(a.get("points_summary", "-"))}</div>'
            f'</div>',
            unsafe_allow_html=True,
        )
        st.button(
            f"Inspect {a['title']}",
            key=f"top_{mode}_{setup.replace(' ', '_')}_{sym}",
            on_click=pick_stock,
            args=(mode, sym),
        )


def why_lines(a):
    lines = []
    for item in a.get("votes", []):
        if isinstance(item, dict):
            val = item.get("vote", 0)
            txt = item.get("reason") or item.get("strategy") or ""
        else:
            _, val, txt = item
        if a["side"] == "BUY" and val > 0 and txt:
            lines.append("🟢 " + str(txt))
        elif a["side"] == "SELL" and val < 0 and txt:
            lines.append("🔴 " + str(txt))
        elif a["side"] == "WAIT" and val != 0 and txt:
            lines.append(("🟢 " if val > 0 else "🔴 ") + str(txt))
    return lines[:6] + ["⚠️ " + str(c) for c in a.get("cautions", [])]


def verdict_box(a, mode):
    if mode == "fno" and a.get("fno_setup") in ("BUY CALL", "BUY PUT", "SELL CALL", "SELL PUT"):
        setup = a["fno_setup"]
        strike_disp = a.get("fno_strike", strike_text(a, setup))
        cls_name = "v-buy" if setup in ("BUY CALL", "SELL PUT") else "v-sell"
        return (
            '<div class="verdict %s"><h2>%s — %s</h2><p>%s · %s</p></div>'
            % (
                cls_name,
                html.escape(setup),
                html.escape(strike_disp),
                html.escape(a.get("best_horizon", "")),
                html.escape(a.get("till_when", "")),
            )
        )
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
    _, a = item
    active = 1 if a["side"] in ("BUY", "SELL") else 0
    return (active, abs(a.get("score", 0)))


def render_mode(
    mode,
    results,
    intro,
    special=None,
    top_n=6,
    practice_capital=200000.0,
    practice_risk_pct=1.0,
    min_abs_score=0,
    series_lookup=None,
):
    st.caption(intro)
    special = special or {}
    stocks = {k: v for k, v in results.items() if k not in special}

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

    all_pool = list(special.items()) + ranked
    if mode == "fno":
        setup_filter = st.selectbox(
            "Filter F&O Setups",
            ["ALL", "BUY CALL", "BUY PUT", "SELL CALL", "SELL PUT"],
            key=f"fno_setup_filter_{mode}",
        )
        buy_calls = sorted(
            [(s, a) for s, a in all_pool if a.get("fno_setup") == "BUY CALL" and abs(int(a.get("score", 0))) >= min_abs_score],
            key=_rank_key,
            reverse=True,
        )
        buy_puts = sorted(
            [(s, a) for s, a in all_pool if a.get("fno_setup") == "BUY PUT" and abs(int(a.get("score", 0))) >= min_abs_score],
            key=_rank_key,
            reverse=True,
        )
        sell_opts = sorted(
            [(s, a) for s, a in all_pool if a.get("fno_setup") in ("SELL CALL", "SELL PUT") and abs(int(a.get("score", 0))) >= min_abs_score],
            key=lambda x: abs(x[1].get("score", 0)),
            reverse=True,
        )
        st.markdown(
            '<h3 class="sec sec-find">🎯 Top %d F&O Setups — Clear Call & Put Picks</h3>' % top_n,
            unsafe_allow_html=True,
        )
        if setup_filter == "ALL":
            c_bc, c_bp, c_so = st.columns(3)
            with c_bc:
                render_clean_setup_list(f"Top {top_n} · BUY CALL (CE)", buy_calls, mode, top_n)
            with c_bp:
                render_clean_setup_list(f"Top {top_n} · BUY PUT (PE)", buy_puts, mode, top_n)
            with c_so:
                render_clean_setup_list(f"Top {top_n} · SELL CALL / PUT", sell_opts, mode, top_n)
        else:
            filtered_items = sorted(
                [(s, a) for s, a in all_pool if a.get("fno_setup") == setup_filter and abs(int(a.get("score", 0))) >= min_abs_score],
                key=_rank_key,
                reverse=True,
            )
            render_clean_setup_list(f"Top {top_n} · {setup_filter}", filtered_items, mode, top_n)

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
        show_cards(ups[:top_n], mode)
        if len(ups) > top_n:
            st.caption("Showing top %d of %d. Select any stock below to inspect." % (top_n, len(ups)))

    st.markdown('<h3 class="sec sec-down">%s</h3>' % t_down, unsafe_allow_html=True)
    if not downs:
        st.markdown('<div class="empty">Nothing falling strongly right now.</div>', unsafe_allow_html=True)
    else:
        show_cards(downs[:top_n], mode)
        if len(downs) > top_n:
            st.caption("Showing top %d of %d. Select any stock below to inspect." % (top_n, len(downs)))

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
    st.caption(
        f"**Best Horizon:** {a.get('best_horizon', 'N/A')} · **Till When:** {a.get('till_when', 'N/A')} · "
        f"**Daily Bias:** {a.get('htf_bias', 'N/A')} · **Pillars:** {a.get('pillar_summary', 'N/A')}"
    )
    if mode == "fno":
        st.markdown(
            f"**3 Nearby CE Strikes:** `{a.get('ce_short', '-')}`  \n"
            f"**3 Nearby PE Strikes:** `{a.get('pe_short', '-')}`"
        )

    if label == "negative" and a["side"] == "BUY":
        st.markdown(
            '<div class="warnbox">⚠️ The chart says BUY but the news is negative. Read the headlines below first.</div>',
            unsafe_allow_html=True,
        )

    if a["side"] != "WAIT":
        up = a["side"] == "BUY"
        pts_risk = max(abs(float(a["price"]) - float(a["stop"])), 0.01)
        max_risk_rs = practice_capital * (practice_risk_pct / 100.0)
        est_qty = max(1, int(max_risk_rs // pts_risk))
        if mode == "fno":
            u = a["unit"]
            opt_disp = a.get("fno_strike") if a.get("fno_strike") not in (None, "-", "") else strike_text(a)
            tiles = (
                tile("Option setup", "%s (%s)" % (a.get("fno_setup", "BUY CALL" if up else "BUY PUT"), opt_disp), "t-buy"),
                tile("%s price now" % u.capitalize(), rs(a["price"])),
                tile("Take profit (T1 / T2)", f"{rs(a['target'])} / {rs(a.get('target2'))}", "t-up"),
                tile("Exit (stop loss) at", rs(a["stop"]), "t-down"),
                tile("Practice Risk Cap", f"Rs {max_risk_rs:,.0f} (~{est_qty} units)"),
            )
        else:
            l1, l2, l3 = (
                ("BUY at", "Sell for profit (T1 / T2)", "Sell to stop loss at")
                if up
                else ("SELL (short) at", "Buy back for profit (T1 / T2)", "Buy back to stop loss at")
            )
            tiles = (
                tile(l1, rs(a["price"]), "t-buy"),
                tile(l2, f"{rs(a['target'])} / {rs(a.get('target2'))}", "t-up"),
                tile(l3, rs(a["stop"]), "t-down"),
                tile("Practice Risk Cap", f"Rs {max_risk_rs:,.0f} (~{est_qty} qty)"),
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

    if series_lookup and pick in series_lookup:
        with st.expander("🧪 Quick Historical Backtest Check (Practice Only)"):
            bt = run_quick_backtest(series_lookup[pick], intraday=(mode == "intra"))
            if bt["trades"] == 0:
                st.caption("Not enough qualifying historical signal bars in the lookback window to run a backtest.")
            else:
                b1, b2, b3, b4 = st.columns(4)
                b1.metric("Trades", bt["trades"])
                b2.metric("Win Rate", f"{bt['win_rate']}%")
                b3.metric("Net Return", f"{bt['total_return_pct']:+.2f}%")
                b4.metric("Max Drawdown", f"{bt['max_dd_pct']:.2f}%")

    if heads:
        with st.expander("📰 Latest news", expanded=True):
            for h in heads[:6]:
                st.write("• " + h)

    with st.expander("All stocks & indexes (live table — 3 CE & 3 PE strikes + horizon & points)"):
        sym_search = st.text_input("Search symbol in table", key=f"search_{mode}", placeholder="e.g., NIFTY, OFSS, RELIANCE").strip().upper()
        rows = []
        for sy, x in list(special.items()) + ranked:
            if sym_search and sym_search not in str(x["title"]).upper():
                continue
            if abs(int(x.get("score", 0))) < min_abs_score:
                continue
            if mode == "fno":
                f_setup = x.get("fno_setup", "WAIT")
                f_strike = x.get("fno_strike", "-")
                todo = f"{f_setup} {f_strike}".strip() if f_setup != "WAIT" else x["side"]
            else:
                todo = x["side"]
            rows.append(
                {
                    "Stock": x["title"],
                    "What to do": todo,
                    "3 CE": x.get("ce_short", "-"),
                    "3 PE": x.get("pe_short", "-"),
                    "Horizon": x.get("best_horizon", "-"),
                    "Daily Bias": x.get("htf_bias", "-"),
                    "Score": int(x.get("score", 0)),
                    "ADX": round(float(x.get("adx", 0.0)), 1),
                    "Price now": round(float(x["price"]), 2),
                    "Stop loss": round(float(x["stop"]), 2) if x["side"] != "WAIT" else None,
                    "Target 1": round(float(x["target"]), 2) if x["side"] != "WAIT" else None,
                    "Target 2": round(float(x.get("target2")), 2) if x["side"] != "WAIT" and x.get("target2") is not None else None,
                }
            )
        t = pd.DataFrame(rows)
        try:
            st.dataframe(t, width="stretch", hide_index=True)
        except TypeError:
            st.dataframe(t, use_container_width=True, hide_index=True)


# ------------------------------------------------------------ sidebar (clean controls + practice risk + saved reqs)
st.sidebar.title("Controls")
symbols_all, source = get_universe()
st.sidebar.caption("All stocks loaded: " + source)

saved_settings = st.session_state.req_data.get("settings", {})
top_n = st.sidebar.slider("Top N setups", 3, 15, int(saved_settings.get("top_n", 6)))
min_abs_score = st.sidebar.slider("Min |Score| filter", 0, 10, int(saved_settings.get("min_abs_score", 0)))
strict_fno_rules = st.sidebar.toggle("Strict F&O + Daily Trend filter", value=bool(saved_settings.get("strict_fno_rules", True)))

st.sidebar.divider()
st.sidebar.subheader("Practice Risk Helper")
practice_capital = st.sidebar.number_input(
    "Practice Capital (Rs)",
    min_value=10000.0,
    max_value=100000000.0,
    value=float(saved_settings.get("practice_capital", 200000.0)),
    step=10000.0,
)
practice_risk_pct = st.sidebar.slider(
    "Max Risk / Trade (%)",
    0.25,
    5.0,
    float(saved_settings.get("practice_risk_pct", 1.0)),
    0.25,
)

with st.sidebar.expander("📌 Saved Requirements (Kept)"):
    req_text = st.text_input("Add requirement (kept forever)", placeholder="e.g., Show bank stocks first")
    if st.button("Save requirement"):
        st.session_state.req_data["settings"] = {
            "top_n": top_n,
            "min_abs_score": min_abs_score,
            "strict_fno_rules": strict_fno_rules,
            "practice_capital": practice_capital,
            "practice_risk_pct": practice_risk_pct,
        }
        if req_text.strip():
            st.session_state.req_data = add_requirement(st.session_state.req_data, req_text)
        else:
            st.session_state.req_data = save_req_state(st.session_state.req_data)
        st.success("Saved.")
    for item in st.session_state.req_data.get("requirements", []):
        st.caption(f"#{item.get('id')}: {item.get('text')}")

# ------------------------------------------------------------ top header + top-right Refresh button
now = core.now_ist()
is_open = core.market_open(now)

h_col, r_col = st.columns([5.2, 1.2], vertical_alignment="center")
with h_col:
    st.markdown(
        '<div class="hero"><h1>📈 Stock Signals</h1>'
        '<p><span class="chip %s">%s</span> All stocks · Updated %s IST · refreshes every %d sec · practice mode</p></div>'
        % (
            "chip-open" if is_open else "chip-closed",
            "MARKET OPEN" if is_open else "MARKET CLOSED",
            now.strftime("%d %b, %H:%M"),
            refresh_sec,
        ),
        unsafe_allow_html=True,
    )
with r_col:
    if st.button("🔄 Refresh now", key="top_right_refresh", use_container_width=True):
        st.cache_data.clear()
        st.rerun()

if not is_open:
    st.info("Market is closed (9:15 am to 3:30 pm, Monday to Friday). Showing the latest available market data.")

# ------------------------------------------------------------ fast parallel market data & signals
with st.spinner("Loading all stocks & market signals fast..."):
    try:
        daily = get_fast_batch(tuple(symbols_all), "1y", "1d", chunk_size=60)
    except Exception as e:
        daily = {}
        st.error("Could not download prices: %s" % e)

if not daily:
    st.error("No price data. Check your internet connection, then click '🔄 Refresh now' at top right.")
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
        fno[sym] = enrich_fno_setup(a, strict_rules=strict_fno_rules, daily_ref=None)

special = {}
series_map = {}
try:
    idx_data = get_indexes()
except Exception:
    idx_data = {}
for name, _, step in INDEXES:
    if name in idx_data:
        series_map[name] = idx_data[name]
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
            special[name] = enrich_fno_setup(a, strict_rules=strict_fno_rules, daily_ref=None)

all_sorted_syms = tuple(
    sorted(
        daily.keys(),
        key=lambda s: float((daily[s]["Close"] * daily[s]["Volume"]).tail(20).mean()),
        reverse=True,
    )
)
try:
    intra = get_intraday_map(all_sorted_syms)
except Exception as e:
    intra = {}
    st.error("Could not download 15-minute prices: %s" % e)

for sym, a in list(intra.items()):
    intra[sym] = enrich_fno_setup(a, strict_rules=strict_fno_rules, daily_ref=fno.get(sym))

for sym, df in daily.items():
    if sym not in series_map:
        series_map[sym] = df

fno_all = dict(special)
fno_all.update(fno)
fno_all.update(intra)

# ------------------------------------------------------------ tabs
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
        st.warning("No 15-minute data yet. Click '🔄 Refresh now' at the top right or try again shortly.")
    else:
        render_mode(
            "intra",
            intra,
            "All stocks scanned · Buy and sell on the same day · Close everything by 3:15 pm.",
            top_n=top_n,
            practice_capital=practice_capital,
            practice_risk_pct=practice_risk_pct,
            min_abs_score=min_abs_score,
            series_lookup=series_map,
        )

with tab_f:
    render_mode(
        "fno",
        fno_all,
        "All stocks & indexes · 3 nearby CE & PE strikes · Day vs. Longer-term horizon & key levels.",
        special=special,
        top_n=top_n,
        practice_capital=practice_capital,
        practice_risk_pct=practice_risk_pct,
        min_abs_score=min_abs_score,
        series_lookup=series_map,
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
- **SELL CALL / SELL PUT** = range-bound / low-ADX option-selling watch when trend momentum is flat.
- Each setup shows **3 nearby strikes** (`ATM-1`, `ATM`, `ATM+1`) for `CE` and `PE`, plus horizon (`Intraday` vs. `Swing / Monthly F&O`), daily trend context, and key price points (`Entry`, `SL`, `T1`, `T2`).

**How the bot decides**
It checks 12 indicator strategies grouped across **Trend**, **Momentum**, **Strength & Vol**, and **Participation**, checks daily trend alignment, and lets you test historical win rate/drawdown in the backtest expander. Always read the news box too.
"""
    )
    st.markdown(
        '<div class="notice">⚠️ PRACTICE ONLY. This is a learning tool, not investment advice. '
        "Free prices can be delayed. Signals can be wrong. Never trade money you cannot afford to lose.</div>",
        unsafe_allow_html=True,
    )
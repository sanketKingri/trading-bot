"""
Stock & F&O Trading Terminal (Intraday Equity 15m + F&O Options Call/Put).
- Clean full-width UI (no scanner/risk-control sidebar clutter)
- Separate Intraday Stock SL/Target vs F&O Option SL/T1 + Hold Till (Day / Week / Expiry)
- Persistent Auto-Refresh across browser reloads (URL query-params + saved disk state)
- Interactive Apache ECharts candlesticks, 12-indicator votes, backtest check, and live news

PRACTICE / EDUCATIONAL TOOL. Always verify live prices & option premiums in your broker before real-money trades.
"""
import datetime as dt
import json
from pathlib import Path

import pandas as pd
import streamlit as st
import yfinance as yf

import config
import core
import indicators as ind

IST = core.IST
REQ_FILE = Path(core.BASE) / "requirements_state.json"

# Fixed clean scanner defaults (sidebar controls removed)
TOP_N = 6
MIN_ABS_SCORE = 0
STRICT_FNO_RULES = True
N_INTRA_15M = 60
REFRESH_OPTIONS = ["Off", "60s", "3m", "5m"]

# (Display name, Yahoo Finance ticker, option strike step)
INDEXES = [
    ("NIFTY 50", "^NSEI", 50),
    ("BANK NIFTY", "^NSEBANK", 100),
    ("FINNIFTY", "^CNXFIN", 50),
    ("MIDCPNIFTY", "^NSEMDCP50", 25),
    ("NIFTY NEXT 50", "^NSMIDCP", 100),
    ("SENSEX", "^BSESN", 100),
    ("CRUDE OIL", "CL=F", 50),
]

INDEX_NEWS = {
    "NIFTY 50": "NIFTY 50 share market India",
    "BANK NIFTY": "BANK NIFTY India",
    "FINNIFTY": "FINNIFTY India",
    "MIDCPNIFTY": "NIFTY MIDCAP India",
    "NIFTY NEXT 50": "NIFTY NEXT 50 India",
    "SENSEX": "BSE SENSEX India",
    "CRUDE OIL": "MCX CRUDE OIL price",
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
    page_title="Stock & F&O Trading Terminal",
    page_icon=":material/candlestick_chart:",
    layout="wide",
    initial_sidebar_state="collapsed",
)


# ------------------------------------------------------------ persistent state (auto-refresh)
def load_saved_refresh() -> str:
    if not REQ_FILE.exists():
        return "60s"
    try:
        raw = json.loads(REQ_FILE.read_text(encoding="utf-8"))
        val = (raw.get("settings") or {}).get("refresh_rate", "60s")
        return val if val in REFRESH_OPTIONS else "60s"
    except Exception:
        return "60s"


def persist_refresh_rate() -> None:
    chosen = st.session_state.get("refresh_rate", "60s")
    if chosen not in REFRESH_OPTIONS:
        return
    try:
        raw = json.loads(REQ_FILE.read_text(encoding="utf-8")) if REQ_FILE.exists() else {}
        if not isinstance(raw, dict):
            raw = {}
        raw["updated_at"] = core.now_ist().isoformat(timespec="seconds")
        settings = raw.setdefault("settings", {})
        settings["refresh_rate"] = chosen
        REQ_FILE.write_text(json.dumps(raw, indent=2), encoding="utf-8")
    except Exception:
        pass


# ------------------------------------------------------------ fast cached data loaders
@st.cache_data(ttl="24h", max_entries=2, show_spinner=False)
def get_universe():
    syms, src = core.load_universe()
    fast = core.load_fast_stocks()
    fast_set = set(fast)
    ordered = [s for s in fast if s in set(syms)] + [s for s in syms if s not in fast_set]
    lots = core.load_lot_sizes()
    return ordered, lots, src


@st.cache_data(ttl="15m", max_entries=4, refresh_mode="background", show_spinner=False)
def get_daily_all(symbols: tuple[str, ...]):
    return core.download(list(symbols), "3mo", "1d", retry_missing=True)


@st.cache_data(ttl="90s", max_entries=6, refresh_mode="background", show_spinner=False)
def get_intraday_raw(symbols: tuple[str, ...]):
    return core.download(list(symbols), "5d", "15m", retry_missing=True)


@st.cache_data(ttl="90s", max_entries=2, refresh_mode="background", show_spinner=False)
def get_indexes():
    """Fetch all 7 NSE/Commodity indexes + USD/INR in one batch call."""
    tickers = [t for _, t, _ in INDEXES] + ["INR=X"]
    out = {}
    try:
        raw = yf.download(
            tickers,
            period="5d",
            interval="15m",
            group_by="ticker",
            auto_adjust=True,
            threads=True,
            progress=False,
        )
    except Exception:
        return out

    if raw is None or raw.empty or not isinstance(raw.columns, pd.MultiIndex):
        return out

    top = set(raw.columns.get_level_values(0))
    fx = None
    if "INR=X" in top:
        fx_df = raw["INR=X"].dropna(subset=["Close"])
        if not fx_df.empty:
            fx = float(fx_df["Close"].iloc[-1])

    for name, ticker, _ in INDEXES:
        if ticker not in top:
            continue
        df = raw[ticker].dropna(subset=["Close"]).copy()
        if len(df) < 40:
            continue
        df.index = df.index.tz_localize(IST) if df.index.tz is None else df.index.tz_convert(IST)
        if ticker == "CL=F":
            if not fx:
                continue
            df[["Open", "High", "Low", "Close"]] = df[["Open", "High", "Low", "Close"]] * fx
        out[name] = df
    return out


@st.cache_data(ttl="2m", max_entries=200, show_spinner=False)
def get_live_news(query: str, max_items: int = 8):
    return core.news_details(query, max_items=max_items)


@st.cache_data(ttl="10m", max_entries=100, show_spinner=False)
def run_quick_backtest(df: pd.DataFrame, intraday: bool = False) -> dict:
    """Cached historical rule check on matching timeframe (15m for Intraday, 1d for F&O)."""
    if df is None or df.empty:
        return {"trades": 0, "win_rate": 0.0, "total_return_pct": 0.0, "profit_factor": 0.0, "max_dd_pct": 0.0}

    d = df.dropna(subset=["Open", "High", "Low", "Close"]).copy()
    d = d[~d.index.duplicated(keep="last")].sort_index()
    if len(d) < 55:
        return {"trades": 0, "win_rate": 0.0, "total_return_pct": 0.0, "profit_factor": 0.0, "max_dd_pct": 0.0}

    start_idx = max(45, len(d) - (130 if intraday else 160))
    trades = []
    in_trade = None
    cost_pct = float(getattr(config, "COST_PCT_PER_SIDE", 0.0005)) * 2.0

    for i in range(start_idx, len(d) - 1):
        bar = d.iloc[i]
        px, hi, lo = float(bar["Close"]), float(bar["High"]), float(bar["Low"])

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

            if exit_px is None and held >= (12 if intraday else 10):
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
        return {"trades": 0, "win_rate": 0.0, "total_return_pct": 0.0, "profit_factor": 0.0, "max_dd_pct": 0.0}

    wins = sum(1 for r in trades if r > 0)
    gross_win = sum(r for r in trades if r > 0)
    gross_loss = abs(sum(r for r in trades if r < 0))
    pf = (gross_win / gross_loss) if gross_loss > 0 else (9.99 if gross_win > 0 else 0.0)

    equity, peak, max_dd = 1.0, 1.0, 0.0
    for r in trades:
        equity *= max(0.05, 1.0 + r)
        peak = max(peak, equity)
        max_dd = max(max_dd, (peak - equity) / peak)

    return {
        "trades": len(trades),
        "win_rate": round(100.0 * wins / len(trades), 1),
        "total_return_pct": round((equity - 1.0) * 100.0, 2),
        "profit_factor": round(pf, 2),
        "max_dd_pct": round(max_dd * 100.0, 2),
    }


# ------------------------------------------------------------ strike, option SL/T1, hold horizon & trust
def strike_step(price: float) -> float:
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
    return 200


def fmt_strike(k: float, step: float, opt: str) -> str:
    num = f"{k:,.1f}" if step < 5 else f"{k:,.0f}"
    return f"{num} {opt}"


def single_option_strike(a: dict, setup: str | None = None) -> str:
    """Return ONE best ATM option strike (CE or PE) for the F&O trade."""
    step = float(a.get("step") or strike_step(a["price"]))
    atm = round(a["price"] / step) * step
    if setup in ("BUY CALL", "SELL CALL"):
        opt = "CE"
    elif setup in ("BUY PUT", "SELL PUT"):
        opt = "PE"
    elif a["side"] == "BUY":
        opt = "CE"
    elif a["side"] == "SELL":
        opt = "PE"
    else:
        return "-"
    return fmt_strike(atm, step, opt)


def compute_pillars(a: dict) -> dict:
    pillars = {"Trend": 0, "Momentum": 0, "Strength & Vol": 0, "Participation": 0}
    for item in a.get("votes", []):
        name = item["strategy"]
        val = int(item["vote"])
        pillars[PILLAR_MAP.get(name, "Trend")] += val
    summary = " · ".join(f"{k}:{v:+d}" for k, v in pillars.items())
    return {"pillars": pillars, "pillar_summary": summary}


def enrich_intraday(sym: str, a: dict, daily_ref: dict | None = None) -> dict:
    """Prepare Intraday Equity (15m) setup with Stock Cash Entry, SL, T1, T2 (kept strictly separate from Options)."""
    out = dict(a)
    out.update(compute_pillars(a))
    score = int(a.get("score", 0))
    adx_val = float(a.get("adx", 0.0))
    rel_vol = float(a.get("rel_vol", 1.0))
    rr = float(a.get("risk_reward", 0.0))

    htf_side = daily_ref.get("side") if daily_ref else None
    htf_score = int(daily_ref.get("score", 0)) if daily_ref else 0
    htf_aligned = bool(htf_side in ("BUY", "SELL") and a.get("side") == htf_side)
    htf_conflict = bool(htf_side in ("BUY", "SELL") and a.get("side") in ("BUY", "SELL") and htf_side != a.get("side"))
    if htf_conflict:
        out["cautions"] = list(a.get("cautions", [])) + [
            f"Daily trend is {htf_side} ({htf_score:+d}) — intraday counter-trend carries higher risk"
        ]
    out["htf_bias"] = f"{htf_side or 'N/A'} ({htf_score:+d})" if daily_ref else "N/A"
    out["htf_aligned"] = htf_aligned
    out["htf_conflict"] = htf_conflict

    out["fno_setup"] = "WAIT"
    out["fno_strike"] = "-"
    out["hold_label"] = "Today only (Exit by 15:15 IST)" if a["side"] != "WAIT" else "Wait (No Trade)"
    out["hold_detail"] = f"Close all intraday equity positions before {config.SQUARE_OFF[0]:02d}:{config.SQUARE_OFF[1]:02d} IST today."

    trust_pts = _compute_trust(score, adx_val, rel_vol, htf_aligned, htf_conflict, rr, is_intra=True)
    out["trust_pts"] = trust_pts
    out["trust_label"] = _trust_label(trust_pts, active=(a["side"] != "WAIT"))
    return out


def enrich_fno_option(
    sym: str,
    a: dict,
    lot_sizes: dict[str, int],
    intra_ref: dict | None = None,
    is_index: bool = False,
) -> dict:
    """Prepare F&O Options setup (Call/Put) with dedicated Option SL/T1, Lot Size, and Hold Till (never mixed with Intraday)."""
    out = dict(a)
    out.update(compute_pillars(a))
    score = int(a.get("score", 0))
    adx_val = float(a.get("adx", 0.0))
    rel_vol = float(a.get("rel_vol", 1.0))
    rr = float(a.get("risk_reward", 0.0))

    intra_side = intra_ref.get("side") if intra_ref else None
    intra_score = int(intra_ref.get("score", 0)) if intra_ref else 0
    intra_aligned = bool(intra_side in ("BUY", "SELL") and a.get("side") == intra_side)
    intra_conflict = bool(intra_side in ("BUY", "SELL") and a.get("side") in ("BUY", "SELL") and intra_side != a.get("side"))
    if intra_conflict:
        out["cautions"] = list(a.get("cautions", [])) + [
            f"15m momentum is {intra_side} ({intra_score:+d}) — wait for 15m pullback/alignment before buying option"
        ]
    out["htf_bias"] = f"15m: {intra_side} ({intra_score:+d})" if intra_ref else ("Index 15m" if is_index else "Daily Swing")
    out["htf_aligned"] = intra_aligned
    out["htf_conflict"] = intra_conflict

    strong_bull = score >= 5 and adx_val >= 18.0 and (not STRICT_FNO_RULES or (rel_vol >= 1.0 and out["pillars"]["Trend"] >= 1))
    strong_bear = score <= -5 and adx_val >= 18.0 and (not STRICT_FNO_RULES or (rel_vol >= 1.0 and out["pillars"]["Trend"] <= -1))

    if a["side"] == "BUY" and strong_bull:
        setup = "BUY CALL"
        strike = single_option_strike(a, setup)
    elif a["side"] == "SELL" and strong_bear:
        setup = "BUY PUT"
        strike = single_option_strike(a, setup)
    else:
        setup = "WAIT"
        strike = "-"

    out["fno_setup"] = setup
    out["fno_strike"] = strike
    out["lot_size"] = int(lot_sizes.get(sym, lot_sizes.get(a.get("title", ""), 1)))

    # Clear Option SL and Option T1 (distinct from Intraday Stock SL/Target!)
    # ATM option delta ~ 0.50 -> option points move ~ 0.50 * spot move
    spot_sl_move = abs(float(a["price"]) - float(a["stop"]))
    spot_t1_move = abs(float(a["target"]) - float(a["price"]))
    spot_t2_move = abs(float(a["target2"]) - float(a["price"]))
    out["opt_sl_pts"] = round(0.50 * spot_sl_move, 2)
    out["opt_t1_pts"] = round(0.50 * spot_t1_move, 2)
    out["opt_t2_pts"] = round(0.50 * spot_t2_move, 2)
    out["opt_sl_pct"] = 25.0   # hard option premium stop loss rule: -25%
    out["opt_t1_pct"] = 45.0   # hard option premium Target 1 rule: +45%

    # Clear Holding Horizon for Options ("until when to hold")
    if setup == "WAIT":
        hold_label = "Wait (Do Not Buy Option)"
        hold_detail = "Weak/sideways setup — buying options in chop loses money to theta decay."
    elif is_index:
        if abs(score) >= 8 and adx_val >= 24:
            hold_label = "Today or 1–2 Days (Weekly Expiry)"
            hold_detail = "Strong index trend — book T1 intraday or carry 1–2 days max (avoid expiry-day theta)."
        else:
            hold_label = "Intraday Option (Exit Today by 15:15 IST)"
            hold_detail = "Index 15m option setup — exit before 15:15 IST today to avoid overnight gap risk."
    else:
        if abs(score) >= 8 and adx_val >= 25:
            hold_label = "1–3 Weeks (Monthly Expiry)"
            hold_detail = "Strong daily trend — buy Current/Next Month ATM option; trail SL to cost after Option T1."
        elif abs(score) >= 6 and adx_val >= 20:
            hold_label = "This Week (2–5 Trading Days)"
            hold_detail = "Swing option setup — hold 2 to 5 days until Option T1 (+45%) or Spot Target 1 hits."
        else:
            hold_label = "Short Swing (1–2 Days)"
            hold_detail = "Exit within 1–2 days if Option T1 hits or if momentum stalls (avoid time decay)."

    out["hold_label"] = hold_label
    out["hold_detail"] = hold_detail

    trust_pts = _compute_trust(score, adx_val, rel_vol, intra_aligned or (not is_index and abs(score) >= 6), intra_conflict, rr, is_intra=is_index)
    out["trust_pts"] = trust_pts
    out["trust_label"] = _trust_label(trust_pts, active=(setup != "WAIT"))
    return out


def _compute_trust(score: int, adx_val: float, rel_vol: float, aligned: bool, conflict: bool, rr: float, is_intra: bool) -> int:
    pts = min(45, int(abs(score) / 12.0 * 45))
    pts += 20 if adx_val >= 22 else (12 if adx_val >= 18 else 0)
    pts += 15 if rel_vol >= 1.2 else (8 if rel_vol >= 1.0 else 0)
    pts += 15 if aligned else (0 if conflict else 5)
    pts += 5 if rr >= 1.8 else 0
    if conflict:
        pts = max(15, pts - 25)
    return max(0, min(95, pts))


def _trust_label(pts: int, active: bool) -> str:
    if not active:
        return "WAIT"
    if pts >= 75:
        return f"HIGH TRUST ({pts}%)"
    if pts >= 55:
        return f"MODERATE ({pts}%)"
    return f"CAUTION ({pts}%)"


# ------------------------------------------------------------ UI badges & charts
def verdict_badge(a: dict, mode: str) -> str:
    if mode == "fno":
        label = a.get("fno_setup", "WAIT")
        if label != "WAIT" and a.get("fno_strike", "-") != "-":
            label = f"{label} · {a['fno_strike']}"
        if label.startswith("BUY CALL"):
            return f":green-badge[:material/trending_up: {label}]"
        if label.startswith("BUY PUT"):
            return f":red-badge[:material/trending_down: {label}]"
        return f":gray-badge[:material/pause_circle: {label}]"

    label = a["verdict"]
    if a["side"] == "BUY":
        return f":green-badge[:material/trending_up: {label}]"
    if a["side"] == "SELL":
        return f":red-badge[:material/trending_down: {label}]"
    return f":gray-badge[:material/pause_circle: {label}]"


def trust_badge(a: dict) -> str:
    pts = a.get("trust_pts", 0)
    lbl = a.get("trust_label", "WAIT")
    if lbl == "WAIT":
        return ":gray-badge[WAIT]"
    if pts >= 75:
        return f":green-badge[:material/verified: {lbl}]"
    if pts >= 55:
        return f":blue-badge[:material/shield: {lbl}]"
    return f":orange-badge[:material/warning: {lbl}]"


def build_candlestick_echarts(sym: str, a: dict) -> dict:
    d = a["chart"].copy()
    if getattr(d.index, "tz", None) is not None:
        d.index = d.index.tz_convert(IST).tz_localize(None)
    d = d.reset_index()
    tcol = d.columns[0]
    fmt = "%d %b %H:%M" if a.get("is_intraday") else "%d %b"
    d["label"] = pd.to_datetime(d[tcol]).dt.strftime(fmt)

    anchor_col = "vwap" if a.get("is_intraday") else "ema50"
    anchor_name = "VWAP" if a.get("is_intraday") else "50-EMA"
    cols = ["label", "Open", "Close", "Low", "High", "ema9", "ema21", "st_line", anchor_col]
    chart_df = d[cols].round(2)

    lows = [float(chart_df["Low"].min())]
    highs = [float(chart_df["High"].max())]
    if a["side"] != "WAIT":
        lows.extend([float(a["stop"]), float(a["target"]), float(a["target2"])])
        highs.extend([float(a["stop"]), float(a["target"]), float(a["target2"])])
    lo, hi = min(lows), max(highs)
    pad = max((hi - lo) * 0.06, 0.5)

    mark_data = []
    if a["side"] != "WAIT":
        mark_data = [
            {"name": "Spot Entry", "yAxis": float(a["price"]), "lineStyle": {"color": "#38bdf8", "type": "dashed", "width": 1.6}},
            {"name": "Spot SL", "yAxis": float(a["stop"]), "lineStyle": {"color": "#f87171", "type": "dashed", "width": 1.8}},
            {"name": "Spot T1", "yAxis": float(a["target"]), "lineStyle": {"color": "#34d399", "type": "dashed", "width": 1.8}},
            {"name": "Spot T2", "yAxis": float(a["target2"]), "lineStyle": {"color": "#2dd4bf", "type": "dotted", "width": 1.8}},
        ]

    candle_series = {
        "type": "candlestick",
        "name": sym,
        "encode": {"x": "label", "y": ["Open", "Close", "Low", "High"]},
        "itemStyle": {
            "color": "#34d399",
            "color0": "#f87171",
            "borderColor": "#34d399",
            "borderColor0": "#f87171",
        },
    }
    if mark_data:
        candle_series["markLine"] = {
            "symbol": ["none", "none"],
            "label": {"position": "insideEndTop", "formatter": "{b}: Rs {c}"},
            "data": mark_data,
        }

    return {
        "tooltip": {"trigger": "axis", "axisPointer": {"type": "cross"}},
        "legend": {"top": 0},
        "grid": {"left": 62, "right": 24, "top": 36, "bottom": 68},
        "dataset": {"source": chart_df},
        "xAxis": {"type": "category", "boundaryGap": True},
        "yAxis": {
            "type": "value",
            "min": round(lo - pad, 2),
            "max": round(hi + pad, 2),
            "axisLabel": {"formatter": "Rs {value}"},
        },
        "dataZoom": [
            {"type": "inside", "start": 10, "end": 100},
            {"type": "slider", "bottom": 8, "height": 22, "start": 10, "end": 100},
        ],
        "series": [
            candle_series,
            {"type": "line", "name": "EMA 9", "showSymbol": False, "lineStyle": {"width": 1.5}, "encode": {"x": "label", "y": "ema9"}},
            {"type": "line", "name": "EMA 21", "showSymbol": False, "lineStyle": {"width": 1.5}, "encode": {"x": "label", "y": "ema21"}},
            {"type": "line", "name": "Supertrend", "showSymbol": False, "lineStyle": {"width": 2}, "encode": {"x": "label", "y": "st_line"}},
            {"type": "line", "name": anchor_name, "showSymbol": False, "lineStyle": {"width": 1.8, "type": "dashed"}, "encode": {"x": "label", "y": anchor_col}},
        ],
    }


def build_momentum_echarts(a: dict) -> dict:
    d = a["chart"].copy()
    if getattr(d.index, "tz", None) is not None:
        d.index = d.index.tz_convert(IST).tz_localize(None)
    d = d.reset_index()
    tcol = d.columns[0]
    fmt = "%d %b %H:%M" if a.get("is_intraday") else "%d %b"
    d["label"] = pd.to_datetime(d[tcol]).dt.strftime(fmt)
    mom_df = d[["label", "rsi", "srsi_k", "hist"]].round(2)

    return {
        "tooltip": {"trigger": "axis"},
        "legend": {"top": 0},
        "grid": {"left": 48, "right": 52, "top": 34, "bottom": 30},
        "dataset": {"source": mom_df},
        "xAxis": {"type": "category"},
        "yAxis": [
            {"type": "value", "name": "RSI / StochRSI", "min": 0, "max": 100},
            {"type": "value", "name": "MACD Hist"},
        ],
        "series": [
            {
                "type": "line",
                "name": "RSI (14)",
                "yAxisIndex": 0,
                "showSymbol": False,
                "encode": {"x": "label", "y": "rsi"},
                "markLine": {
                    "symbol": ["none", "none"],
                    "data": [{"yAxis": 70, "name": "OB 70"}, {"yAxis": 50, "name": "Mid 50"}, {"yAxis": 30, "name": "OS 30"}],
                },
            },
            {
                "type": "line",
                "name": "StochRSI %K",
                "yAxisIndex": 0,
                "showSymbol": False,
                "lineStyle": {"type": "dashed", "width": 1.4},
                "encode": {"x": "label", "y": "srsi_k"},
            },
            {"type": "bar", "name": "MACD Hist", "yAxisIndex": 1, "encode": {"x": "label", "y": "hist"}},
        ],
    }


# ------------------------------------------------------------ analysis detail (drawer & inline)
def render_analysis_body(sym: str, a: dict, mode: str, series_df: pd.DataFrame | None, key_prefix: str):
    news_query = INDEX_NEWS.get(sym, f"{sym} share NSE")
    news_lbl, news_score, articles = get_live_news(news_query, max_items=8)

    with st.container(horizontal=True, vertical_alignment="center"):
        st.markdown(f"### {a['title']} · Spot Rs {a['price']:,.2f} ({a['change_pct']:+.2f}%)")
        st.markdown(f"{verdict_badge(a, mode)} · {trust_badge(a)} · Score **{a['score']:+d} / {a['n']}**")

    if news_lbl == "negative" and a["side"] == "BUY":
        st.warning(
            "Chart says BUY, but recent Google News carries negative headlines. Read news below before risking real money!",
            icon=":material/warning:",
        )
    for c in a.get("cautions", []):
        st.caption(f":material/info: {c}")

    if mode == "fno":
        # Strictly F&O Option Plan (separate from Intraday Cash!)
        with st.grid(4, gap="small"):
            st.metric(
                "Option to Buy",
                a.get("fno_strike", "-"),
                f"{a.get('fno_setup', 'WAIT')} · 1 Lot = {a.get('lot_size', 1)} qty",
                delta_color="off",
                border=True,
                height="stretch",
            )
            st.metric(
                "Option SL (Exit Loss)",
                "-25% Premium",
                f"≈ -Rs {a.get('opt_sl_pts', 0):.1f}/qty · Spot SL Rs {a['stop']:,.2f}",
                delta_color="off",
                border=True,
                height="stretch",
            )
            st.metric(
                "Option T1 (Book Profit)",
                "+45% Premium",
                f"≈ +Rs {a.get('opt_t1_pts', 0):.1f}/qty · Spot T1 Rs {a['target']:,.2f}",
                delta_color="off",
                border=True,
                height="stretch",
            )
            st.metric(
                "Hold Option Until",
                a.get("hold_label", "-"),
                a.get("htf_bias", "Daily Swing"),
                delta_color="off",
                border=True,
                height="stretch",
            )

        st.caption(f"**Option hold rule:** {a.get('hold_detail', '-')} · **Spot T2 reference:** Rs {a['target2']:,.2f}")

        # Optional live broker premium calculator (gives exact Option SL & T1 in Rupees!)
        if a.get("fno_setup") != "WAIT":
            with st.container(border=True):
                prem = st.number_input(
                    f"Optional: Enter live {a['fno_strike']} premium from your broker app (Rs) to get exact Option SL & T1",
                    min_value=0.0,
                    max_value=50000.0,
                    value=0.0,
                    step=5.0,
                    key=f"{key_prefix}_prem_{sym}",
                )
                if prem > 0:
                    opt_sl_px = round(prem * 0.75, 2)
                    opt_t1_px = round(prem * 1.45, 2)
                    opt_t2_px = round(prem * 1.85, 2)
                    lot_qty = int(a.get("lot_size", 1))
                    risk_lot = round((prem - opt_sl_px) * lot_qty, 0)
                    prof_lot = round((opt_t1_px - prem) * lot_qty, 0)
                    st.success(
                        f"**Exact Option Levels ({a['fno_strike']}):** Buy at **Rs {prem:,.2f}** · "
                        f"**Option SL:** **Rs {opt_sl_px:,.2f}** (-25% | 1-Lot risk Rs {risk_lot:,.0f}) · "
                        f"**Option T1:** **Rs {opt_t1_px:,.2f}** (+45% | 1-Lot profit Rs {prof_lot:,.0f}) · "
                        f"**Option T2:** **Rs {opt_t2_px:,.2f}** (+85%)",
                        icon=":material/calculate:",
                    )
    else:
        # Strictly Intraday Stock Cash Plan (never mixed with Options!)
        with st.grid(4, gap="small"):
            st.metric(
                "Intraday Stock Entry",
                f"Rs {a['price']:,.2f}",
                f"Zone {a['entry_low']:,.2f} - {a['entry_high']:,.2f}",
                delta_color="off",
                border=True,
                height="stretch",
            )
            st.metric(
                "Intraday Stock SL",
                f"Rs {a['stop']:,.2f}",
                f"{((a['stop'] / a['price']) - 1) * 100:+.2f}%",
                delta_color="normal",
                border=True,
                height="stretch",
            )
            st.metric(
                "Intraday Target 1 / T2",
                f"Rs {a['target']:,.2f}",
                f"T2: Rs {a['target2']:,.2f} (R:R 1:{a['risk_reward']:.1f})",
                delta_color="normal",
                border=True,
                height="stretch",
            )
            st.metric(
                "Hold Intraday Until",
                a.get("hold_label", "-"),
                f"Daily Bias: {a.get('htf_bias', 'N/A')}",
                delta_color="off",
                border=True,
                height="stretch",
            )
        st.caption(f"**Intraday rule:** {a.get('hold_detail', '-')} · **4 Pillars:** {a.get('pillar_summary', '-')}")

    anchor_used = "VWAP" if a.get("is_intraday") else "50-EMA"
    st.markdown(
        f"**Indicators used:** `EMA 9/21/50` · `{anchor_used}` · `Supertrend (10,3)` · "
        f"`MACD (12,26,9)` · `RSI (14)` · `StochRSI` · `ADX (14)` · `Ichimoku` · `OBV` · `Bollinger (20,2)` · `Breakout` · `Volume`"
    )

    pat = a.get("pattern")
    if pat:
        if pat[2] > 0:
            st.success(f"**Chart pattern: {pat[0]}** — {pat[1]}", icon=":material/show_chart:")
        elif pat[2] < 0:
            st.error(f"**Chart pattern: {pat[0]}** — {pat[1]}", icon=":material/show_chart:")
        else:
            st.info(f"**Chart pattern: {pat[0]}** — {pat[1]}", icon=":material/show_chart:")

    st.echarts_chart(
        build_candlestick_echarts(sym, a),
        height=390,
        key=f"{key_prefix}_candle_{sym}",
        alt=f"Candlestick chart for {sym} with EMA 9, EMA 21, Supertrend, entry, stop loss, and target lines",
    )
    st.echarts_chart(
        build_momentum_echarts(a),
        height=190,
        key=f"{key_prefix}_mom_{sym}",
        alt=f"RSI, Stochastic RSI, and MACD histogram for {sym}",
    )

    if series_df is not None and not series_df.empty:
        bt_exp = st.expander("Historical backtest accuracy check on this symbol", icon=":material/history:", on_change="rerun")
        if bt_exp.open:
            with bt_exp:
                bt = run_quick_backtest(series_df, intraday=bool(a.get("is_intraday")))
                if bt["trades"] == 0:
                    st.caption("Not enough qualifying historical signal bars in the lookback window.")
                else:
                    with st.grid(5, gap="small"):
                        st.metric("Past trades", str(bt["trades"]), border=True)
                        st.metric("Win rate", f"{bt['win_rate']}%", border=True)
                        st.metric("Profit factor", f"{bt['profit_factor']:.2f}", border=True)
                        st.metric("Net return", f"{bt['total_return_pct']:+.2f}%", border=True)
                        st.metric("Max drawdown", f"{bt['max_dd_pct']:.2f}%", border=True)
                    st.caption("Backtested on recent historical bars with Stop Loss / Target 1 and 0.05% per-side costs. Past results do not guarantee future trades.")

    col_ind, col_news = st.columns([1.2, 1], gap="medium")
    with col_ind:
        with st.container(border=True):
            st.subheader("All 12 indicator votes", icon=":material/checklist:", anchor=False)
            vdf = pd.DataFrame(a["votes"])
            vdf["signal"] = vdf["vote"].map({1: "🟢 Bullish", -1: "🔴 Bearish", 0: "⚪ Neutral"})
            st.dataframe(
                vdf[["strategy", "signal", "reading", "reason"]],
                hide_index=True,
                width="stretch",
                alt=f"12-indicator breakdown for {sym}",
                column_config={
                    "strategy": st.column_config.TextColumn("Indicator", pinned=True),
                    "signal": st.column_config.TextColumn("Vote"),
                    "reading": st.column_config.TextColumn("Reading"),
                    "reason": st.column_config.TextColumn("Signal logic"),
                },
            )
            piv = a["pivots"]
            st.caption(
                f"Pivots — S2: Rs {piv['s2']:,.2f} · S1: Rs {piv['s1']:,.2f} · "
                f"Pivot: Rs {piv['pivot']:,.2f} · R1: Rs {piv['r1']:,.2f} · R2: Rs {piv['r2']:,.2f} · "
                f"ATR(14): Rs {a['atr']:,.2f}"
            )

    with col_news:
        with st.container(border=True):
            with st.container(horizontal=True, vertical_alignment="center"):
                st.subheader("Live news & sentiment", icon=":material/newspaper:", anchor=False)
                if st.button("", icon=":material/refresh:", key=f"{key_prefix}_nref_{sym}", help="Refresh live news"):
                    get_live_news.clear()
            nbadge = (
                ":green-badge[Positive]"
                if news_lbl == "positive"
                else ":red-badge[Negative]"
                if news_lbl == "negative"
                else ":gray-badge[Neutral]"
            )
            st.markdown(f"{nbadge} · Score **{news_score:+d}** · {core.now_ist().strftime('%H:%M:%S')} IST")
            if not articles:
                st.caption("No recent headlines found for this symbol.")
            else:
                for art in articles[:6]:
                    tag = (
                        ":green-badge[+]"
                        if art["sentiment"] == "positive"
                        else ":red-badge[-]"
                        if art["sentiment"] == "negative"
                        else ":gray-badge[•]"
                    )
                    st.markdown(f"{tag} [{art['title']}]({art['link']})")
                    meta = " · ".join(p for p in [art["source"], art["published"]] if p)
                    if meta:
                        st.caption(meta)


@st.dialog("Detailed chart, indicators & live news", width="large", position="right", icon=":material/candlestick_chart:")
def open_analysis_drawer(sym: str, a: dict, mode: str, series_df: pd.DataFrame | None):
    render_analysis_body(sym, a, mode, series_df, key_prefix=f"drawer_{mode}")


# ------------------------------------------------------------ card, clear call/put, and screener
def _rank_key(item):
    _, a = item
    active = 1 if (a.get("fno_setup") != "WAIT" or a["side"] in ("BUY", "SELL")) else 0
    return (active, int(a.get("trust_pts", 0)), abs(a.get("score", 0)), float(a.get("adx", 0.0)))


def render_signal_card(sym: str, a: dict, mode: str, sel_key: str) -> bool:
    clicked = False
    with st.container(border=True, height="stretch"):
        with st.container(horizontal=True, vertical_alignment="center"):
            st.markdown(f"**{a['title']}** · Rs {a['price']:,.2f} ({a['change_pct']:+.2f}%)")
            st.markdown(verdict_badge(a, mode))

        badges = [trust_badge(a), f"Score **{abs(a['score'])}/{a['n']}**"]
        if a.get("htf_aligned"):
            badges.append(":blue-badge[MTF Aligned]")
        if a.get("pattern"):
            badges.append(f":violet-badge[{a['pattern'][0]}]")
        st.markdown(" · ".join(badges))

        if a["side"] == "WAIT" or (mode == "fno" and a.get("fno_setup") == "WAIT"):
            st.caption(f"No clear setup right now (Score {a['score']:+d}, ADX {a['adx']:.1f}). Wait for stronger confirmation.")
        else:
            if mode == "fno":
                rows = {
                    "Option to buy": f"{a['fno_setup']} · {a['fno_strike']} (1 Lot={a['lot_size']})",
                    "Option SL": f"-25% prem (≈ -Rs {a['opt_sl_pts']:.1f} · Spot Rs {a['stop']:,.2f})",
                    "Option T1": f"+45% prem (≈ +Rs {a['opt_t1_pts']:.1f} · Spot Rs {a['target']:,.2f})",
                    "Hold until": a["hold_label"],
                }
            else:
                act = "Intraday Entry"
                rows = {
                    act: f"Rs {a['price']:,.2f} (Zone {a['entry_low']:,.2f} - {a['entry_high']:,.2f})",
                    "Intraday SL": f"Rs {a['stop']:,.2f}",
                    "Intraday T1 / T2": f"Rs {a['target']:,.2f} / Rs {a['target2']:,.2f}",
                    "Hold until": a["hold_label"],
                }
            st.table(rows, border="horizontal", alt=f"Trade levels for {a['title']}")

        st.space("stretch")
        if st.button(
            "Analyze chart & news",
            icon=":material/query_stats:",
            key=f"{mode}_card_{sym}",
            width="stretch",
        ):
            st.session_state[sel_key] = sym
            clicked = True
    return clicked


def render_clear_call_put_picks(all_pool: list[tuple[str, dict]], mode: str, sel_key: str) -> str | None:
    """Clear F&O Call & Put picks showing ONE option, Option SL & T1, Spot trigger, and Hold Until."""
    st.subheader(f"Clear F&O Call & Put Picks (Top {TOP_N} — Option SL, Option T1 & Hold Until)", icon=":material/target:", anchor=False)
    pick_filter = st.segmented_control(
        "Filter Call / Put picks",
        ["Both (Call & Put)", "BUY CALL Only", "BUY PUT Only"],
        default="Both (Call & Put)",
        required=True,
        key=f"clear_cp_filter_{mode}",
    )

    calls = sorted([(s, a) for s, a in all_pool if a.get("fno_setup") == "BUY CALL"], key=_rank_key, reverse=True)
    puts = sorted([(s, a) for s, a in all_pool if a.get("fno_setup") == "BUY PUT"], key=_rank_key, reverse=True)

    clicked_sym = None

    def _draw_list(title: str, items: list[tuple[str, dict]], is_call: bool):
        nonlocal clicked_sym
        st.markdown(f"#### {title}")
        if not items:
            st.info("No qualifying F&O option setups right now.", icon=":material/hourglass_empty:")
            return
        for sym, a in items[:TOP_N]:
            with st.container(border=True):
                with st.container(horizontal=True, vertical_alignment="center"):
                    st.markdown(f"**{a['title']}** · Spot Rs {a['price']:,.2f} ({a['change_pct']:+.2f}%)")
                    badge = f":green-badge[BUY CALL · {a['fno_strike']}]" if is_call else f":red-badge[BUY PUT · {a['fno_strike']}]"
                    st.markdown(f"{badge} · {trust_badge(a)}")
                st.markdown(
                    f"**Option SL:** `-25% premium` (≈ `-Rs {a['opt_sl_pts']:.1f}` | Spot SL `Rs {a['stop']:,.2f}`) · "
                    f"**Option T1:** `+45% premium` (≈ `+Rs {a['opt_t1_pts']:.1f}` | Spot T1 `Rs {a['target']:,.2f}`)"
                )
                st.caption(f"**Lot size:** {a['lot_size']} qty · **Hold until:** {a['hold_label']} — {a['hold_detail']}")
                if st.button(f"Open chart & live option calculator ({a['title']})", icon=":material/query_stats:", key=f"clear_{mode}_{sym}", width="stretch"):
                    st.session_state[sel_key] = sym
                    clicked_sym = sym

    if pick_filter == "Both (Call & Put)":
        c1, c2 = st.columns(2, gap="medium")
        with c1:
            _draw_list(f"Top {TOP_N} BUY CALL (CE)", calls, True)
        with c2:
            _draw_list(f"Top {TOP_N} BUY PUT (PE)", puts, False)
    elif pick_filter == "BUY CALL Only":
        _draw_list(f"Top {TOP_N} BUY CALL (CE)", calls, True)
    else:
        _draw_list(f"Top {TOP_N} BUY PUT (PE)", puts, False)

    return clicked_sym


def render_screener(mode: str, items: list[tuple[str, dict]], sel_key: str) -> str | None:
    st.subheader(
        "All Stocks — Intraday Screener" if mode == "intra" else "All F&O Stocks & Indexes — Options Screener",
        icon=":material/table_chart:",
        anchor=False,
    )
    col_s, col_side = st.columns([2, 1.5], vertical_alignment="bottom")
    with col_s:
        search = st.text_input("Search any stock or index", key=f"tbl_search_{mode}", placeholder="e.g. NIFTY, RELIANCE, SBIN, ONGC").strip().upper()
    with col_side:
        side_picks = st.pills(
            "Filter signals",
            ["BUY", "SELL", "WAIT"],
            default=["BUY", "SELL", "WAIT"],
            selection_mode="multi",
            key=f"tbl_side_{mode}",
        )

    rows = []
    for sym, x in items:
        if search and search not in sym.upper() and search not in x["title"].upper():
            continue
        if side_picks and x["side"] not in side_picks:
            continue
        if mode == "fno":
            sig = f"{x['fno_setup']} {x['fno_strike']}" if x.get("fno_setup") != "WAIT" else "WAIT"
            row = {
                "symbol": sym,
                "name": x["title"],
                "inspect": ":material/query_stats: Chart",
                "signal": sig,
                "trust": x.get("trust_label", "-"),
                "score": int(x["score"]),
                "price": float(x["price"]),
                "chg_pct": float(x["change_pct"]),
                "opt_sl": f"-25% (≈ -Rs {x['opt_sl_pts']:.1f})" if x.get("fno_setup") != "WAIT" else "-",
                "opt_t1": f"+45% (≈ +Rs {x['opt_t1_pts']:.1f})" if x.get("fno_setup") != "WAIT" else "-",
                "spot_sl": float(x["stop"]) if x["side"] != "WAIT" else None,
                "spot_t1": float(x["target"]) if x["side"] != "WAIT" else None,
                "lot": int(x.get("lot_size", 1)),
                "hold": x.get("hold_label", "-"),
                "adx": float(x["adx"]),
                "rsi": float(x["rsi"]),
                "trend": x["trend"],
            }
        else:
            row = {
                "symbol": sym,
                "name": x["title"],
                "inspect": ":material/query_stats: Chart",
                "signal": x["verdict"],
                "trust": x.get("trust_label", "-"),
                "score": int(x["score"]),
                "price": float(x["price"]),
                "chg_pct": float(x["change_pct"]),
                "spot_sl": float(x["stop"]) if x["side"] != "WAIT" else None,
                "spot_t1": float(x["target"]) if x["side"] != "WAIT" else None,
                "spot_t2": float(x["target2"]) if x["side"] != "WAIT" else None,
                "hold": x.get("hold_label", "-"),
                "adx": float(x["adx"]),
                "rsi": float(x["rsi"]),
                "trend": x["trend"],
            }
        rows.append(row)

    if not rows:
        st.caption("No symbols match your table search / filters.")
        return None

    df = pd.DataFrame(rows)
    click_key = f"{mode}_tbl_click"

    def on_inspect():
        click = st.session_state.get(click_key)
        if click is not None and 0 <= click["row"] < len(df):
            picked = df.iloc[click["row"]]["symbol"]
            st.session_state[sel_key] = picked
            st.session_state["pending_drawer"] = (mode, picked)

    col_cfg = {
        "name": st.column_config.TextColumn("Symbol", pinned=True),
        "inspect": st.column_config.ButtonColumn("Analyze", type="primary", on_click=on_inspect, key=click_key),
        "signal": st.column_config.TextColumn("Option Pick" if mode == "fno" else "Intraday Signal"),
        "trust": st.column_config.TextColumn("Trust"),
        "score": st.column_config.NumberColumn("Score", format="%+d"),
        "price": st.column_config.NumberColumn("Spot (Rs)", format="%.2f"),
        "chg_pct": st.column_config.NumberColumn("Chg %", format="%+.2f%%"),
        "opt_sl": st.column_config.TextColumn("Option SL"),
        "opt_t1": st.column_config.TextColumn("Option T1"),
        "spot_sl": st.column_config.NumberColumn("Spot SL" if mode == "fno" else "Intraday SL", format="%.2f"),
        "spot_t1": st.column_config.NumberColumn("Spot T1" if mode == "fno" else "Intraday T1", format="%.2f"),
        "spot_t2": st.column_config.NumberColumn("Intraday T2", format="%.2f"),
        "lot": st.column_config.NumberColumn("Lot Qty", format="%d"),
        "hold": st.column_config.TextColumn("Hold Until"),
        "adx": st.column_config.NumberColumn("ADX", format="%.1f"),
        "rsi": st.column_config.NumberColumn("RSI", format="%.1f"),
        "trend": st.column_config.LineChartColumn("Trend", color="auto"),
    }

    st.dataframe(
        df.drop(columns=["symbol"]),
        key=f"{mode}_screener_df",
        hide_index=True,
        width="stretch",
        height=400,
        alt=f"{mode} screener showing separate levels and holding horizons",
        column_config=col_cfg,
    )

    pending = st.session_state.pop("pending_drawer", None)
    if pending and pending[0] == mode:
        return pending[1]
    return None


def render_mode(
    mode: str,
    results: dict,
    intro: str,
    missing_syms: list[str],
    expected_count: int,
    special: dict | None = None,
    series_lookup: dict | None = None,
):
    st.caption(intro)
    special = special or {}
    stocks = {k: v for k, v in results.items() if k not in special}
    ranked = sorted(stocks.items(), key=_rank_key, reverse=True)
    ups = [item for item in ranked if item[1]["side"] == "BUY" and (mode != "fno" or item[1].get("fno_setup") == "BUY CALL")]
    downs = [item for item in ranked if item[1]["side"] == "SELL" and (mode != "fno" or item[1].get("fno_setup") == "BUY PUT")]
    high_trust_n = sum(1 for _, a in stocks.items() if a.get("trust_pts", 0) >= 75 and (mode != "fno" or a.get("fno_setup") != "WAIT"))
    sel_key = f"{mode}_sel"

    up_lbl, dn_lbl = ("BUY CALL (Options)", "BUY PUT (Options)") if mode == "fno" else ("Intraday BUY", "Intraday SELL")
    with st.grid(4, gap="medium"):
        st.metric("Stocks loaded", f"{len(stocks)} / {expected_count}", f"{len(missing_syms)} missing" if missing_syms else "All loaded", delta_color="off", border=True, height="stretch")
        st.metric(up_lbl, str(len(ups)), "Bullish setups", delta_color="normal", border=True, height="stretch")
        st.metric(dn_lbl, str(len(downs)), "Bearish setups", delta_color="inverse", border=True, height="stretch")
        st.metric("High trust setups", str(high_trust_n), "Score >= 75% · ADX >= 22", delta_color="off", border=True, height="stretch")

    if missing_syms:
        miss_exp = st.expander(f"Missing / unavailable symbols ({len(missing_syms)} from feed)", icon=":material/warning:")
        with miss_exp:
            st.caption("Yahoo Finance did not return enough bars for these symbols right now (click Refresh now to retry):")
            st.code(", ".join(sorted(missing_syms)))

    clicked_sym = None

    if special:
        st.subheader("Index & Commodity Options (Separate from Stock Cash)", icon=":material/account_balance:", anchor=False)
        with st.grid(3, gap="medium"):
            for sym, a in sorted(special.items(), key=_rank_key, reverse=True):
                if render_signal_card(sym, a, mode, sel_key):
                    clicked_sym = sym

    all_pool = list(special.items()) + ranked
    if mode == "fno":
        clear_clicked = render_clear_call_put_picks(all_pool, mode, sel_key)
        if clear_clicked:
            clicked_sym = clear_clicked

    st.subheader(f"Top {TOP_N} {'Intraday BUY (Stock Cash)' if mode == 'intra' else 'F&O BUY CALL (CE)'} cards", icon=":material/trending_up:", anchor=False)
    if not ups:
        st.info("No bullish setups match right now. Check the full screener table below.", icon=":material/hourglass_empty:")
    else:
        with st.grid(3, gap="medium"):
            for sym, a in ups[:TOP_N]:
                if render_signal_card(sym, a, mode, sel_key):
                    clicked_sym = sym

    st.subheader(f"Top {TOP_N} {'Intraday SELL (Stock Cash)' if mode == 'intra' else 'F&O BUY PUT (PE)'} cards", icon=":material/trending_down:", anchor=False)
    if not downs:
        st.info("No bearish setups match right now.", icon=":material/hourglass_empty:")
    else:
        with st.grid(3, gap="medium"):
            for sym, a in downs[:TOP_N]:
                if render_signal_card(sym, a, mode, sel_key):
                    clicked_sym = sym

    table_picked = render_screener(mode, list(special.items()) + ranked, sel_key)
    if table_picked and table_picked in results:
        clicked_sym = table_picked

    st.subheader("Detailed chart, indicators & live news", icon=":material/analytics:", anchor=False)
    options = list(special.keys()) + [s for s, _ in ranked if s not in special]
    if options:
        if sel_key not in st.session_state or st.session_state[sel_key] not in options:
            st.session_state[sel_key] = options[0]
        pick = st.selectbox("Select or search stock / index", options, key=sel_key)
        s_df = series_lookup.get(pick) if series_lookup else None
        render_analysis_body(pick, results[pick], mode, s_df, key_prefix=f"inline_{mode}")

    if clicked_sym and clicked_sym in results:
        s_df = series_lookup.get(clicked_sym) if series_lookup else None
        open_analysis_drawer(clicked_sym, results[clicked_sym], mode, s_df)


def render_trust_and_checklist():
    st.subheader("Real-Money Checklist (Monday Dec 28) & Intraday vs F&O Option Rules", icon=":material/verified_user:", anchor=False)
    st.error(
        "CRITICAL BEFORE USING REAL MONEY: Yahoo Finance quotes are ~15 minutes delayed and do NOT include live option prices, IV, or Open Interest. "
        "Never place a market order blindly from delayed prices — verify live price & bid-ask spread in your broker app first, and start with 1 small lot.",
        icon=":material/warning:",
    )
    c1, c2 = st.columns(2, gap="medium")
    with c1:
        with st.container(border=True):
            st.markdown("### Intraday (Equity) vs F&O Options — Kept Separate")
            st.markdown("""
- **Intraday Tab (`15m` candles):**
  - Strictly for **same-day Equity Cash / MIS trades**.
  - Shows **Stock Entry**, **Stock SL**, and **Stock Target 1 / 2**.
  - **Hold until:** Today only — exit before **15:15 IST**.
- **F&O Options Tab (`Daily` swing for stocks · `15m` for indexes):**
  - Strictly for **Option Buying (1 clear ATM CE or PE strike)**.
  - **Option SL:** `-25%` on your Option Premium (or Spot SL hit).
  - **Option T1:** `+45%` on your Option Premium (or Spot T1 hit).
  - Enter your live broker premium inside any stock's detail view to get exact **Rs SL & Rs Target 1**.
            """)
    with c2:
        with st.container(border=True):
            st.markdown("### Hold Until When & Monday Safety Rules")
            st.markdown("""
- **Index F&O Options (`NIFTY`, `BANKNIFTY`, `FINNIFTY`, `SENSEX`, `MIDCPNIFTY`):**
  - Hold **Intraday (Exit by 15:15 IST)** unless `|Score| >= 8` & `ADX >= 24` (max `1–2 days`).
- **Stock F&O Options (`Daily` Swing):**
  - `|Score| >= 8` & `ADX >= 25`: **1–3 Weeks (Monthly Expiry)** — buy Current/Next Month ATM option.
  - `|Score| >= 6` & `ADX >= 20`: **This Week (2–5 Trading Days)**.
  - `|Score| = 5`: **Short Swing (1–2 Days)**.
- **Monday Morning Rule:** Skip fresh trades between **09:15–09:30 IST** while gap volatility settles, prefer **`HIGH TRUST (75%+)`** setups, and avoid buying options when `ADX < 20` or news is negative.
            """)


# ------------------------------------------------------------ top header + persistent auto-refresh
if "refresh_rate" not in st.session_state:
    saved_refresh = load_saved_refresh()
else:
    saved_refresh = st.session_state["refresh_rate"]

now = core.now_ist()
is_open = core.market_open(now)

with st.container(horizontal=True, vertical_alignment="center"):
    with st.container(gap=None):
        st.title("Stock & F&O Trading Terminal", icon=":material/candlestick_chart:", anchor=False)
        chip = ":green-badge[MARKET OPEN]" if is_open else ":gray-badge[MARKET CLOSED]"
        st.markdown(f"{chip} · Updated {now.strftime('%d %b %Y, %H:%M')} IST · Intraday Equity separate from F&O Options")
    refresh_rate = st.segmented_control(
        "Auto-refresh",
        REFRESH_OPTIONS,
        default=saved_refresh,
        required=True,
        key="refresh_rate",
        bind="query-params",
        on_change=persist_refresh_rate,
    )
    if st.button("Refresh now", icon=":material/refresh:", type="primary", key="top_refresh"):
        st.cache_data.clear()
        st.rerun()

run_every = None if refresh_rate == "Off" else refresh_rate
symbols_all, lot_sizes, universe_source = get_universe()


@st.fragment(run_every=run_every)
def live_terminal():
    tab_intra, tab_fno, tab_trust = st.tabs(
        [
            ":material/bolt: Intraday Equity (15m)",
            ":material/trending_up: F&O Options (Call / Put)",
            ":material/verified_user: Real-Money Checklist",
        ],
        on_change="rerun",
    )

    if tab_trust.open:
        with tab_trust:
            render_trust_and_checklist()
        return

    cur_now = core.now_ist()
    cur_open = core.market_open(cur_now)
    frac = min(1.0, max(0.1, core.minutes_since_open(cur_now) / 375.0)) if cur_open else 1.0

    def _analyze_daily(raw_map):
        out = {}
        for sym, df in raw_map.items():
            try:
                a = ind.analyze(df, intraday=False, day_fraction=frac)
            except Exception:
                a = None
            if a:
                a["title"], a["unit"], a["step"] = sym, "stock", strike_step(a["price"])
                out[sym] = a
        return out

    # TAB 1: INTRADAY EQUITY (15m) — strictly stock cash Entry, SL, T1/T2
    if tab_intra.open:
        with tab_intra:
            if cur_open and (
                core.minutes_since_open(cur_now) < config.NO_TRADE_FIRST_MINUTES
                or cur_now.time() >= dt.time(*config.LAST_ENTRY)
            ):
                st.warning("Outside prime intraday window (09:30–14:45 IST). Avoid chasing new entries.", icon=":material/schedule:")

            target_syms = tuple(symbols_all[:N_INTRA_15M])
            with st.skeleton(height=360):
                intra_raw = get_intraday_raw(target_syms)
                daily_sub = get_daily_all(target_syms)

            if not intra_raw:
                st.error("Could not load 15-minute NSE data. Check your internet connection and click Refresh now.", icon=":material/error:")
                return

            daily_analysis = _analyze_daily(daily_sub)
            intra = {}
            for sym, df in intra_raw.items():
                try:
                    d = df.dropna(subset=["Close"]).copy()
                    d.index = d.index.tz_localize(IST) if d.index.tz is None else d.index.tz_convert(IST)
                    a = ind.analyze(d, intraday=True)
                except Exception:
                    a = None
                if a:
                    a["title"], a["unit"], a["step"] = sym, "stock", strike_step(a["price"])
                    intra[sym] = enrich_intraday(sym, a, daily_ref=daily_analysis.get(sym))

            missing_intra = [s for s in target_syms if s not in intra]
            render_mode(
                "intra",
                intra,
                f"Intraday Equity (15m) across top {len(target_syms)} liquid NSE stocks. Strictly stock cash Entry, SL & Targets — close before 15:15 IST.",
                missing_syms=missing_intra,
                expected_count=len(target_syms),
                series_lookup=intra_raw,
            )

    # TAB 2: F&O OPTIONS (CALL / PUT) — strictly Daily Swing stocks + 7 Indexes, Option SL/T1 & Hold Until
    if tab_fno.open:
        with tab_fno:
            with st.skeleton(height=360):
                daily_raw = get_daily_all(tuple(symbols_all))
                idx_raw = get_indexes()

            if not daily_raw and not idx_raw:
                st.error("Could not load F&O price data. Click Refresh now.", icon=":material/error:")
                return

            sorted_syms = tuple(
                sorted(
                    daily_raw.keys(),
                    key=lambda s: float((daily_raw[s]["Close"] * daily_raw[s]["Volume"]).tail(20).mean()),
                    reverse=True,
                )
            )
            with st.skeleton(height=280):
                intra_raw = get_intraday_raw(sorted_syms[:N_INTRA_15M])

            daily_analysis = _analyze_daily(daily_raw)
            intra_conf = {}
            for sym, df in intra_raw.items():
                try:
                    d = df.dropna(subset=["Close"]).copy()
                    d.index = d.index.tz_localize(IST) if d.index.tz is None else d.index.tz_convert(IST)
                    a = ind.analyze(d, intraday=True)
                    if a:
                        intra_conf[sym] = a
                except Exception:
                    continue

            # Index & Commodity F&O Options
            special = {}
            missing_idx = []
            series_fno = {}
            for name, _, step in INDEXES:
                if name not in idx_raw:
                    missing_idx.append(name)
                    continue
                try:
                    a = ind.analyze(idx_raw[name], intraday=True)
                except Exception:
                    a = None
                if a:
                    a["title"], a["unit"], a["step"] = name, name.title() if name != "SENSEX" else "Sensex", step
                    special[name] = enrich_fno_option(name, a, lot_sizes, intra_ref=None, is_index=True)
                    series_fno[name] = idx_raw[name]
                else:
                    missing_idx.append(name)

            # Stock F&O Options (ALWAYS keep Daily Swing SL/T1 — NEVER overwrite with Intraday SL/T1!)
            fno_stocks = {}
            for sym, a in daily_analysis.items():
                fno_stocks[sym] = enrich_fno_option(sym, a, lot_sizes, intra_ref=intra_conf.get(sym), is_index=False)
                series_fno[sym] = daily_raw[sym]

            fno_combined = dict(special)
            fno_combined.update(fno_stocks)
            missing_fno = missing_idx + [s for s in symbols_all if s not in fno_stocks]

            render_mode(
                "fno",
                fno_combined,
                f"F&O Options ({len(symbols_all)} NSE stocks on Daily Swing + {len(INDEXES)} Indexes on 15m). Shows ONE Call/Put strike, Option SL (-25%), Option T1 (+45%), and Hold Until.",
                missing_syms=missing_fno,
                expected_count=len(symbols_all),
                special=special,
                series_lookup=series_fno,
            )


live_terminal()

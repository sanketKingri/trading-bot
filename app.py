"""
Stock & F&O Trading Terminal (Intraday 15m + F&O Call/Put).
- Intraday first, then F&O with ONE recommended Call/Put strike, Entry, SL, Target 1/2
- Exact NSE F&O lot sizing, hold duration (Day / Week / Expiry), and transparent Trust Rating
- Full 218+ NSE F&O stock & 7 index coverage with Missing Ticker tracker
- Interactive Apache ECharts candlesticks, momentum indicators, and live news

PRACTICE / LEARNING ONLY. Not investment advice. No orders are ever placed.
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
    initial_sidebar_state="expanded",
)


# ------------------------------------------------------------ saved settings & requirements
def load_req_state() -> dict:
    default_data = {
        "updated_at": core.now_ist().isoformat(timespec="seconds"),
        "requirements": [
            {"id": 1, "text": "Show Intraday first, then F&O Call/Put with ONE recommended strike, Entry, SL, and Target."},
            {"id": 2, "text": "Cover all NSE F&O stocks and indexes and list any missing symbols clearly."},
            {"id": 3, "text": "Show exact F&O lot count to buy, holding duration (Day / Week / Expiry), and honest signal trust score."},
        ],
        "settings": {
            "top_n": 6,
            "strict_fno_rules": True,
            "practice_capital": 200000.0,
            "practice_risk_pct": 1.0,
            "min_abs_score": 0,
            "n_intra_15m": 60,
            "scan_all_15m": False,
        },
    }
    if not REQ_FILE.exists():
        return default_data
    try:
        raw = json.loads(REQ_FILE.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            return default_data
        reqs = raw.get("requirements") or raw.get("history") or default_data["requirements"]
        prefs = raw.get("settings") or raw.get("preferences") or {}
        settings = dict(default_data["settings"])
        if "top_n" in prefs:
            settings["top_n"] = int(prefs["top_n"])
        if "strict_fno_rules" in prefs:
            settings["strict_fno_rules"] = bool(prefs["strict_fno_rules"])
        elif "use_fno_filter" in prefs:
            settings["strict_fno_rules"] = bool(prefs["use_fno_filter"])
        if "practice_capital" in prefs or "capital" in prefs:
            settings["practice_capital"] = float(prefs.get("practice_capital", prefs.get("capital")))
        if "practice_risk_pct" in prefs or "risk_pct" in prefs:
            settings["practice_risk_pct"] = float(prefs.get("practice_risk_pct", prefs.get("risk_pct")))
        if "min_abs_score" in prefs:
            settings["min_abs_score"] = int(prefs["min_abs_score"])
        return {"updated_at": raw.get("updated_at", ""), "requirements": reqs, "settings": settings}
    except Exception:
        return default_data


def save_req_state(data: dict) -> dict:
    data["updated_at"] = core.now_ist().isoformat(timespec="seconds")
    REQ_FILE.write_text(json.dumps(data, indent=2), encoding="utf-8")
    return data


st.session_state.setdefault("req_data", load_req_state())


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
    """Cached backtest check on historical bars using exact matching timeframe."""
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


# ------------------------------------------------------------ strike, lot sizing, holding horizon & trust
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
    """Return ONE best ATM option strike (CE or PE) to take for the signal."""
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


def enrich_setup(
    sym: str,
    a: dict,
    lot_sizes: dict[str, int],
    capital: float,
    risk_pct: float,
    strict_rules: bool = True,
    daily_ref: dict | None = None,
) -> dict:
    """Attach ONE recommended option, lot count, holding period, and honest trust rating."""
    out = dict(a)
    score = int(a.get("score", 0))
    adx_val = float(a.get("adx", 0.0))
    rel_vol = float(a.get("rel_vol", 1.0))
    rr = float(a.get("risk_reward", 0.0))
    out.update(compute_pillars(a))

    htf_side = daily_ref.get("side") if daily_ref else None
    htf_score = int(daily_ref.get("score", 0)) if daily_ref else 0
    htf_conflict = bool(htf_side in ("BUY", "SELL") and a.get("side") in ("BUY", "SELL") and htf_side != a.get("side"))
    htf_aligned = bool(htf_side in ("BUY", "SELL") and a.get("side") == htf_side)
    if htf_conflict:
        out["cautions"] = list(a.get("cautions", [])) + [
            f"Daily trend is {htf_side} (score {htf_score:+d}) — fighting daily trend lowers reliability"
        ]
    out["htf_bias"] = f"{htf_side or 'N/A'} ({htf_score:+d})" if daily_ref else ("Daily Chart" if not a.get("is_intraday") else "N/A")
    out["htf_conflict"] = htf_conflict
    out["htf_aligned"] = htf_aligned

    strong_bull = (
        score >= 5
        and adx_val >= 18.0
        and (not strict_rules or (rel_vol >= 1.05 and out["pillars"]["Trend"] >= 1 and not htf_conflict))
    )
    strong_bear = (
        score <= -5
        and adx_val >= 18.0
        and (not strict_rules or (rel_vol >= 1.05 and out["pillars"]["Trend"] <= -1 and not htf_conflict))
    )

    if a["side"] == "BUY" and (strong_bull or not strict_rules):
        setup = "BUY CALL"
        strike = single_option_strike(a, setup)
    elif a["side"] == "SELL" and (strong_bear or not strict_rules):
        setup = "BUY PUT"
        strike = single_option_strike(a, setup)
    else:
        setup = "WAIT"
        strike = "-"

    out["fno_setup"] = setup
    out["fno_strike"] = strike

    # Holding duration: Day vs Week vs Monthly Expiry
    is_intra = bool(a.get("is_intraday", False))
    if setup == "WAIT":
        hold_label = "Wait (No Trade)"
        hold_detail = "Do not enter until score >= 5 and ADX >= 18"
    elif is_intra and not htf_aligned:
        hold_label = "Day Trade (Today only)"
        hold_detail = f"Exit before {config.SQUARE_OFF[0]:02d}:{config.SQUARE_OFF[1]:02d} IST today"
    elif abs(score) >= 8 and adx_val >= 25 and (htf_aligned or not is_intra):
        hold_label = "Monthly / Till Expiry (1–3 Weeks)"
        hold_detail = "Strong daily trend — hold to Target 2 or trail Supertrend till monthly expiry"
    elif abs(score) >= 6 and adx_val >= 20 and (htf_aligned or not is_intra):
        hold_label = "Weekly Swing (2–5 Days)"
        hold_detail = "Hold this week (2–5 days) until Target 1 / Target 2 or Stop Loss"
    else:
        hold_label = "Day Trade (Today only)"
        hold_detail = f"Intraday momentum only — close before {config.SQUARE_OFF[0]:02d}:{config.SQUARE_OFF[1]:02d} IST"

    out["hold_label"] = hold_label
    out["hold_detail"] = hold_detail

    # Exact Lot / Quantity Sizing ("How many lots to buy")
    lot_size = int(lot_sizes.get(sym, lot_sizes.get(a.get("title", ""), 1)))
    max_risk_rs = float(capital) * (float(risk_pct) / 100.0)
    risk_per_unit = max(abs(float(a["price"]) - float(a["stop"])), 0.01)
    equity_qty = max(1, int(max_risk_rs // risk_per_unit))
    risk_1_lot = round(lot_size * risk_per_unit, 0)

    if lot_size <= 1:
        lots_to_buy = 1
        lot_text = f"{equity_qty} shares (Risk Rs {equity_qty * risk_per_unit:,.0f})"
        lot_warning = False
    elif risk_1_lot <= max_risk_rs:
        lots_to_buy = max(1, int(max_risk_rs // risk_1_lot))
        lot_text = f"{lots_to_buy} Lot{'s' if lots_to_buy > 1 else ''} ({lots_to_buy * lot_size:,} qty) · Risk Rs {lots_to_buy * risk_1_lot:,.0f}"
        lot_warning = False
    else:
        lots_to_buy = 1
        lot_text = f"1 Lot ({lot_size:,} qty) = Rs {risk_1_lot:,.0f} risk (Over your Rs {max_risk_rs:,.0f} budget!)"
        lot_warning = True

    out["lot_size"] = lot_size
    out["equity_qty"] = equity_qty
    out["lots_to_buy"] = lots_to_buy
    out["risk_1_lot"] = risk_1_lot
    out["lot_text"] = lot_text
    out["lot_warning"] = lot_warning

    # Honest Signal Trust Score (0–100) & Rating
    trust_pts = 0
    trust_pts += min(45, int(abs(score) / 12.0 * 45))
    trust_pts += 20 if adx_val >= 22 else (12 if adx_val >= 18 else 0)
    trust_pts += 15 if rel_vol >= 1.2 else (8 if rel_vol >= 1.0 else 0)
    trust_pts += 15 if (htf_aligned or (not is_intra and abs(score) >= 6)) else (0 if htf_conflict else 5)
    trust_pts += 5 if rr >= 1.8 else 0
    if htf_conflict:
        trust_pts = max(15, trust_pts - 25)
    trust_pts = max(0, min(95, trust_pts))  # capped at 95%: no indicator is 100% certain

    if setup == "WAIT":
        trust_label = "WAIT"
    elif trust_pts >= 75:
        trust_label = f"HIGH TRUST ({trust_pts}%)"
    elif trust_pts >= 55:
        trust_label = f"MODERATE ({trust_pts}%)"
    else:
        trust_label = f"CAUTION ({trust_pts}%)"

    out["trust_pts"] = trust_pts
    out["trust_label"] = trust_label
    return out


# ------------------------------------------------------------ UI badges & charts
def verdict_badge(a: dict, mode: str) -> str:
    if mode == "fno":
        label = a.get("fno_setup", "WAIT")
        if label != "WAIT" and a.get("fno_strike", "-") != "-":
            label = f"{label} · {a['fno_strike']}"
    else:
        label = a["verdict"]

    if a["side"] == "BUY" and (mode != "fno" or a.get("fno_setup") == "BUY CALL"):
        return f":green-badge[:material/trending_up: {label}]"
    if a["side"] == "SELL" and (mode != "fno" or a.get("fno_setup") == "BUY PUT"):
        return f":red-badge[:material/trending_down: {label}]"
    return f":gray-badge[:material/pause_circle: {label}]"


def trust_badge(a: dict) -> str:
    pts = a.get("trust_pts", 0)
    lbl = a.get("trust_label", "WAIT")
    if a.get("fno_setup") == "WAIT" and a.get("side") == "WAIT":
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
            {"name": "Entry", "yAxis": float(a["price"]), "lineStyle": {"color": "#38bdf8", "type": "dashed", "width": 1.6}},
            {"name": "Stop loss", "yAxis": float(a["stop"]), "lineStyle": {"color": "#f87171", "type": "dashed", "width": 1.8}},
            {"name": "Target 1", "yAxis": float(a["target"]), "lineStyle": {"color": "#34d399", "type": "dashed", "width": 1.8}},
            {"name": "Target 2", "yAxis": float(a["target2"]), "lineStyle": {"color": "#2dd4bf", "type": "dotted", "width": 1.8}},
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
        st.markdown(f"### {a['title']} · Rs {a['price']:,.2f} ({a['change_pct']:+.2f}%)")
        st.markdown(f"{verdict_badge(a, mode)} · {trust_badge(a)} · Score **{a['score']:+d} / {a['n']}**")

    if news_lbl == "negative" and a["side"] == "BUY":
        st.warning(
            "Chart says BUY, but recent Google News carries negative headlines. Read news below before entering!",
            icon=":material/warning:",
        )
    if a.get("lot_warning") and mode == "fno":
        st.warning(
            f"Position risk warning: {a['lot_text']}. Reduce capital exposure or skip if this risk is too large.",
            icon=":material/account_balance_wallet:",
        )
    for c in a.get("cautions", []):
        st.caption(f":material/info: {c}")

    # Action summary metrics
    with st.grid(4, gap="small"):
        if mode == "fno" and a.get("fno_setup") != "WAIT":
            st.metric(
                "Option to buy (1 pick)",
                a.get("fno_strike", "-"),
                f"{a.get('fno_setup')} · Entry Rs {a['price']:,.2f}",
                delta_color="off",
                border=True,
                height="stretch",
            )
        else:
            st.metric(
                "Entry point / zone",
                f"Rs {a['price']:,.2f}",
                f"Zone {a['entry_low']:,.2f} - {a['entry_high']:,.2f}",
                delta_color="off",
                border=True,
                height="stretch",
            )
        st.metric(
            "Stop loss (SL)",
            f"Rs {a['stop']:,.2f}",
            f"{((a['stop'] / a['price']) - 1) * 100:+.2f}%",
            delta_color="normal",
            border=True,
            height="stretch",
        )
        st.metric(
            "Target 1 / Target 2",
            f"Rs {a['target']:,.2f}",
            f"T2: Rs {a['target2']:,.2f} (R:R 1:{a['risk_reward']:.1f})",
            delta_color="normal",
            border=True,
            height="stretch",
        )
        st.metric(
            "Lots & Hold till",
            f"{a['lots_to_buy']} Lot ({a['lot_size']} qty)" if mode == "fno" else f"{a['equity_qty']} Shares",
            a.get("hold_label", "-"),
            delta_color="off",
            border=True,
            height="stretch",
        )

    st.caption(
        f"**Hold guidance:** {a.get('hold_detail', '-')} · **Lot & risk:** {a.get('lot_text', '-')} · "
        f"**Daily Bias:** {a.get('htf_bias', 'N/A')} · **4 Pillars:** {a.get('pillar_summary', '-')}"
    )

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

    # Backtest check (on demand so it doesn't slow down page load)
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
            badges.append(":blue-badge[Daily Aligned]")
        if a.get("pattern"):
            badges.append(f":violet-badge[{a['pattern'][0]}]")
        st.markdown(" · ".join(badges))

        if a["side"] == "WAIT" or (mode == "fno" and a.get("fno_setup") == "WAIT"):
            st.caption(f"No clear setup right now (Score {a['score']:+d}, ADX {a['adx']:.1f}). Wait for stronger confirmation.")
        else:
            if mode == "fno":
                rows = {
                    "Option to buy": f"{a['fno_setup']} · {a['fno_strike']}",
                    "Entry point (spot)": f"Rs {a['price']:,.2f}",
                    "Stop loss (SL)": f"Rs {a['stop']:,.2f}",
                    "Target (T1 / T2)": f"Rs {a['target']:,.2f} / Rs {a['target2']:,.2f}",
                    "Lots & Hold": f"{a['lots_to_buy']} Lot ({a['lot_size']} qty) · {a['hold_label']}",
                }
            else:
                act = "BUY point" if a["side"] == "BUY" else "SELL point"
                rows = {
                    act: f"Rs {a['price']:,.2f} (Zone {a['entry_low']:,.2f} - {a['entry_high']:,.2f})",
                    "Stop loss (SL)": f"Rs {a['stop']:,.2f}",
                    "Target (T1 / T2)": f"Rs {a['target']:,.2f} / Rs {a['target2']:,.2f}",
                    "Qty & Hold": f"{a['equity_qty']} shares · {a['hold_label']}",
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


def render_clear_call_put_picks(all_pool: list[tuple[str, dict]], mode: str, top_n: int, min_abs_score: int, sel_key: str) -> str | None:
    """Clear Call & Put picks showing ONLY ONE recommended option, entry point, SL, Target, Lots, and Hold till."""
    st.subheader(f"Clear Call & Put Picks (Top {top_n} — Single Option, SL, Target & Hold Plan)", icon=":material/target:", anchor=False)
    pick_filter = st.segmented_control(
        "Filter Call / Put picks",
        ["Both (Call & Put)", "BUY CALL Only", "BUY PUT Only"],
        default="Both (Call & Put)",
        required=True,
        key=f"clear_cp_filter_{mode}",
    )

    calls = sorted(
        [(s, a) for s, a in all_pool if a.get("fno_setup") == "BUY CALL" and abs(a["score"]) >= min_abs_score],
        key=_rank_key,
        reverse=True,
    )
    puts = sorted(
        [(s, a) for s, a in all_pool if a.get("fno_setup") == "BUY PUT" and abs(a["score"]) >= min_abs_score],
        key=_rank_key,
        reverse=True,
    )

    clicked_sym = None

    def _draw_list(title: str, items: list[tuple[str, dict]], is_call: bool):
        nonlocal clicked_sym
        st.markdown(f"#### {title}")
        if not items:
            st.info("No qualifying setups under current filters.", icon=":material/hourglass_empty:")
            return
        for sym, a in items[:top_n]:
            with st.container(border=True):
                with st.container(horizontal=True, vertical_alignment="center"):
                    st.markdown(f"**{a['title']}** · Spot Rs {a['price']:,.2f} ({a['change_pct']:+.2f}%)")
                    badge = f":green-badge[BUY CALL · {a['fno_strike']}]" if is_call else f":red-badge[BUY PUT · {a['fno_strike']}]"
                    st.markdown(f"{badge} · {trust_badge(a)}")
                st.markdown(
                    f"**Entry:** `Rs {a['price']:,.2f}` · **SL:** `Rs {a['stop']:,.2f}` · "
                    f"**Target 1:** `Rs {a['target']:,.2f}` · **Target 2:** `Rs {a['target2']:,.2f}` (R:R `1:{a['risk_reward']:.1f}`)"
                )
                st.caption(f"**Buy:** {a['lot_text']} · **Hold:** {a['hold_label']} ({a['hold_detail']})")
                if st.button(f"Open chart & indicators ({a['title']})", icon=":material/query_stats:", key=f"clear_{mode}_{sym}", width="stretch"):
                    st.session_state[sel_key] = sym
                    clicked_sym = sym

    if pick_filter == "Both (Call & Put)":
        c1, c2 = st.columns(2, gap="medium")
        with c1:
            _draw_list(f"Top {top_n} BUY CALL (CE)", calls, True)
        with c2:
            _draw_list(f"Top {top_n} BUY PUT (PE)", puts, False)
    elif pick_filter == "BUY CALL Only":
        _draw_list(f"Top {top_n} BUY CALL (CE)", calls, True)
    else:
        _draw_list(f"Top {top_n} BUY PUT (PE)", puts, False)

    return clicked_sym


def render_screener(mode: str, items: list[tuple[str, dict]], sel_key: str, min_abs_score: int) -> str | None:
    st.subheader("All Stocks & F&O Live Screener", icon=":material/table_chart:", anchor=False)
    col_s, col_side = st.columns([2, 1.5], vertical_alignment="bottom")
    with col_s:
        search = st.text_input("Search any stock or index", key=f"tbl_search_{mode}", placeholder="e.g. NIFTY, RELIANCE, SBIN, ONGC, MARICO").strip().upper()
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
        if abs(int(x.get("score", 0))) < min_abs_score:
            continue
        sig = (
            f"{x['fno_setup']} {x['fno_strike']}" if mode == "fno" and x.get("fno_setup") != "WAIT" else x["verdict"]
        )
        rows.append(
            {
                "symbol": sym,
                "name": x["title"],
                "inspect": ":material/query_stats: Chart",
                "signal": sig,
                "trust": x.get("trust_label", "-"),
                "score": int(x["score"]),
                "price": float(x["price"]),
                "chg_pct": float(x["change_pct"]),
                "stop": float(x["stop"]) if x["side"] != "WAIT" else None,
                "target": float(x["target"]) if x["side"] != "WAIT" else None,
                "target2": float(x["target2"]) if x["side"] != "WAIT" else None,
                "lots": f"{x['lots_to_buy']} Lot ({x['lot_size']})" if mode == "fno" else f"{x['equity_qty']} qty",
                "hold": x.get("hold_label", "-"),
                "adx": float(x["adx"]),
                "rsi": float(x["rsi"]),
                "trend": x["trend"],
            }
        )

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

    st.dataframe(
        df.drop(columns=["symbol"]),
        key=f"{mode}_screener_df",
        hide_index=True,
        width="stretch",
        height=400,
        alt=f"{mode} complete screener showing signals, option strikes, SL, targets, lot count, and hold horizon",
        column_config={
            "name": st.column_config.TextColumn("Symbol", pinned=True),
            "inspect": st.column_config.ButtonColumn("Analyze", type="primary", on_click=on_inspect, key=click_key),
            "signal": st.column_config.TextColumn("Trade / Option"),
            "trust": st.column_config.TextColumn("Trust"),
            "score": st.column_config.NumberColumn("Score", format="%+d"),
            "price": st.column_config.NumberColumn("Entry (Rs)", format="%.2f"),
            "chg_pct": st.column_config.NumberColumn("Chg %", format="%+.2f%%"),
            "stop": st.column_config.NumberColumn("SL", format="%.2f"),
            "target": st.column_config.NumberColumn("Target 1", format="%.2f"),
            "target2": st.column_config.NumberColumn("Target 2", format="%.2f"),
            "lots": st.column_config.TextColumn("Buy Qty / Lots"),
            "hold": st.column_config.TextColumn("Hold Till"),
            "adx": st.column_config.NumberColumn("ADX", format="%.1f"),
            "rsi": st.column_config.NumberColumn("RSI", format="%.1f"),
            "trend": st.column_config.LineChartColumn("Trend", color="auto"),
        },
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
    top_n: int = 6,
    min_abs_score: int = 0,
    series_lookup: dict | None = None,
):
    st.caption(intro)
    special = special or {}
    stocks = {k: v for k, v in results.items() if k not in special}
    ranked = sorted(stocks.items(), key=_rank_key, reverse=True)
    ups = [item for item in ranked if item[1]["side"] == "BUY" and (mode != "fno" or item[1].get("fno_setup") == "BUY CALL")]
    downs = [item for item in ranked if item[1]["side"] == "SELL" and (mode != "fno" or item[1].get("fno_setup") == "BUY PUT")]
    high_trust_n = sum(1 for _, a in stocks.items() if a.get("trust_pts", 0) >= 75 and a.get("fno_setup") != "WAIT")
    sel_key = f"{mode}_sel"

    # Top KPI strip
    up_lbl, dn_lbl = ("BUY CALL", "BUY PUT") if mode == "fno" else ("BUY", "SELL")
    with st.grid(4, gap="medium"):
        st.metric("Stocks loaded", f"{len(stocks)} / {expected_count}", f"{len(missing_syms)} missing" if missing_syms else "All loaded", delta_color="off", border=True, height="stretch")
        st.metric(up_lbl, str(len(ups)), "Bullish signals", delta_color="normal", border=True, height="stretch")
        st.metric(dn_lbl, str(len(downs)), "Bearish signals", delta_color="inverse", border=True, height="stretch")
        st.metric("High trust setups", str(high_trust_n), "Score >= 75% · ADX >= 22", delta_color="off", border=True, height="stretch")

    # Explicit Missing Stocks Tracker (per request #4)
    if missing_syms:
        miss_exp = st.expander(f"Missing / unavailable symbols ({len(missing_syms)} from feed)", icon=":material/warning:")
        with miss_exp:
            st.caption("Yahoo Finance did not return enough intraday/daily bars for these symbols right now (click Refresh now to retry):")
            st.code(", ".join(sorted(missing_syms)))

    clicked_sym = None

    if special:
        st.subheader("All Index & Commodity F&O Signals", icon=":material/account_balance:", anchor=False)
        with st.grid(3, gap="medium"):
            for sym, a in sorted(special.items(), key=_rank_key, reverse=True):
                if render_signal_card(sym, a, mode, sel_key):
                    clicked_sym = sym

    all_pool = list(special.items()) + ranked
    if mode == "fno":
        clear_clicked = render_clear_call_put_picks(all_pool, mode, top_n, min_abs_score, sel_key)
        if clear_clicked:
            clicked_sym = clear_clicked

    st.subheader(f"Top {top_n} {'Bullish BUY' if mode == 'intra' else 'BUY CALL'} cards", icon=":material/trending_up:", anchor=False)
    if not ups:
        st.info("No bullish setups match right now. Check the full screener below or loosen Strict F&O filter in sidebar.", icon=":material/hourglass_empty:")
    else:
        with st.grid(3, gap="medium"):
            for sym, a in ups[:top_n]:
                if render_signal_card(sym, a, mode, sel_key):
                    clicked_sym = sym

    st.subheader(f"Top {top_n} {'Bearish SELL' if mode == 'intra' else 'BUY PUT'} cards", icon=":material/trending_down:", anchor=False)
    if not downs:
        st.info("No bearish setups match right now.", icon=":material/hourglass_empty:")
    else:
        with st.grid(3, gap="medium"):
            for sym, a in downs[:top_n]:
                if render_signal_card(sym, a, mode, sel_key):
                    clicked_sym = sym

    table_picked = render_screener(mode, list(special.items()) + ranked, sel_key, min_abs_score)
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


def render_trust_and_guide():
    st.subheader("How much can you trust this & how lot/hold rules work", icon=":material/verified_user:", anchor=False)
    c1, c2 = st.columns(2, gap="medium")
    with c1:
        with st.container(border=True):
            st.markdown("### Honest Trust Reality Check (Please Read)")
            st.markdown("""
- **No trading bot is 100% accurate.** Even strong technical strategies typically win **45% to 60%** of trades. Profitability comes from cutting losses at **Stop Loss** and letting winners reach **Target 1 / Target 2 (1:1.8 to 1:3 R:R)**.
- **Data delay:** Free Yahoo Finance quotes are **~15 minutes delayed** — fine for swings/setups, but always check live bid/ask price in your broker app before buying.
- **No Option Chain / IV / Greeks:** Free feeds do not show live Option Premiums, Implied Volatility (IV), or Open Interest (OI). If IV is unusually high (e.g. before earnings/RBI/budget), option prices can drop even if the stock moves slowly.
- **How to use Trust Badges:**
  - **HIGH TRUST (75%+):** Score `>= 7/12`, `ADX >= 22`, strong volume, and Daily + 15m aligned.
  - **MODERATE (55–74%):** Clean setup, verify the Historical Backtest expander and news first.
  - **CAUTION (<55%):** Counter-trend or weak ADX — better to skip or size smaller.
            """)
    with c2:
        with st.container(border=True):
            st.markdown("### Lots, Holding Time & 12 Indicators")
            st.markdown("""
- **Lots to buy:** Calculated directly from **official NSE F&O lot sizes** (`fo_mktlots.csv`) and your **Practice Capital + Max Risk %** in the sidebar. If even `1 Lot` risks more than your budget, the app flags a warning.
- **Hold till when:**
  - **Day Trade (Today only):** Exit before `15:15 IST` (no overnight gap risk).
  - **Weekly Swing (2–5 Days):** Score `>= 6`, `ADX >= 20`, Daily aligned — hold this week for Target 1/2.
  - **Monthly / Till Expiry (1–3 Weeks):** Score `>= 8`, `ADX >= 25`, Daily aligned — ride trend with Supertrend trailing stop.
- **12 Indicators Checked:** `EMA 9/21/50`, `VWAP / 50-EMA`, `Supertrend (10,3)`, `MACD (12,26,9)`, `RSI (14)`, `StochRSI`, `ADX (14)`, `Ichimoku Cloud`, `OBV`, `Bollinger Bands`, `ORB / 20D Breakout`, `Volume & Candle`.
            """)
    st.warning("Practice & educational analysis only — not financial advice. Always verify live prices & option chain in your broker before placing real trades.", icon=":material/info:")


# ------------------------------------------------------------ sidebar controls
saved_settings = st.session_state.req_data.get("settings", {})
symbols_all, lot_sizes, universe_source = get_universe()

with st.sidebar:
    st.title("Scanner & Risk Controls", icon=":material/tune:")
    st.caption(f"{universe_source} · {len(INDEXES)} indexes")

    top_n = st.slider("Top N setups per section", 3, 15, int(saved_settings.get("top_n", 6)), key="top_n")
    min_abs_score = st.slider("Minimum |Score| filter (out of 12)", 0, 10, int(saved_settings.get("min_abs_score", 0)), key="min_abs_score")
    strict_fno_rules = st.toggle("Strict F&O + Daily trend filter", value=bool(saved_settings.get("strict_fno_rules", True)), key="strict_fno_rules")
    scan_all_15m = st.toggle("Intraday: scan ALL 218 stocks (slower)", value=bool(saved_settings.get("scan_all_15m", False)), key="scan_all_15m")
    n_intra_15m = len(symbols_all) if scan_all_15m else st.slider("Intraday 15m stocks to scan", 20, 120, int(saved_settings.get("n_intra_15m", 60)), step=10, key="n_intra_15m")

    st.subheader("Lot & Risk Sizing", icon=":material/account_balance_wallet:")
    practice_capital = st.number_input("Trading Capital (Rs)", min_value=10000.0, max_value=100000000.0, value=float(saved_settings.get("practice_capital", 200000.0)), step=10000.0, key="practice_capital")
    practice_risk_pct = st.slider("Max Risk per Trade (%)", 0.25, 5.0, float(saved_settings.get("practice_risk_pct", 1.0)), 0.25, key="practice_risk_pct")

    if st.button("Save settings locally", icon=":material/save:", width="stretch"):
        st.session_state.req_data["settings"] = {
            "top_n": top_n,
            "min_abs_score": min_abs_score,
            "strict_fno_rules": strict_fno_rules,
            "practice_capital": practice_capital,
            "practice_risk_pct": practice_risk_pct,
            "n_intra_15m": n_intra_15m,
            "scan_all_15m": scan_all_15m,
        }
        st.session_state.req_data = save_req_state(st.session_state.req_data)
        st.success("Saved.")


# ------------------------------------------------------------ top header + refresh
now = core.now_ist()
is_open = core.market_open(now)

with st.container(horizontal=True, vertical_alignment="center"):
    with st.container(gap=None):
        st.title("Stock & F&O Trading Terminal", icon=":material/candlestick_chart:", anchor=False)
        chip = ":green-badge[MARKET OPEN]" if is_open else ":gray-badge[MARKET CLOSED]"
        st.markdown(f"{chip} · Updated {now.strftime('%d %b %Y, %H:%M')} IST · Intraday first · Single F&O Option + Lot & Hold Plan")
    refresh_rate = st.segmented_control(
        "Auto-refresh",
        ["Off", "60s", "3m", "5m"],
        default="60s",
        required=True,
        key="refresh_rate",
    )
    if st.button("Refresh now", icon=":material/refresh:", type="primary", key="top_refresh"):
        st.cache_data.clear()
        st.rerun()

run_every = None if refresh_rate == "Off" else refresh_rate


@st.fragment(run_every=run_every)
def live_terminal():
    # Tab order per user request #3: Intraday FIRST, then F&O, then Trust & Rules
    tab_intra, tab_fno, tab_trust = st.tabs(
        [
            ":material/bolt: Intraday (15m)",
            ":material/trending_up: F&O: Call / Put",
            ":material/verified_user: Trust & Lot Rules",
        ],
        on_change="rerun",
    )

    if tab_trust.open:
        with tab_trust:
            render_trust_and_guide()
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

    if tab_intra.open:
        with tab_intra:
            if cur_open and (
                core.minutes_since_open(cur_now) < config.NO_TRADE_FIRST_MINUTES
                or cur_now.time() >= dt.time(*config.LAST_ENTRY)
            ):
                st.warning("Outside prime intraday window (09:30–14:45 IST). Avoid chasing new entries.", icon=":material/schedule:")

            target_syms = tuple(symbols_all) if scan_all_15m else tuple(symbols_all[:n_intra_15m])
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
                    intra[sym] = enrich_setup(sym, a, lot_sizes, practice_capital, practice_risk_pct, strict_rules=strict_fno_rules, daily_ref=daily_analysis.get(sym))

            missing_intra = [s for s in target_syms if s not in intra]
            render_mode(
                "intra",
                intra,
                f"15-minute intraday scan of top {len(target_syms)} liquid NSE stocks. Close intraday trades before 15:15 IST.",
                missing_syms=missing_intra,
                expected_count=len(target_syms),
                top_n=top_n,
                min_abs_score=min_abs_score,
                series_lookup=intra_raw,
            )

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
            target_15m = sorted_syms if scan_all_15m else sorted_syms[:n_intra_15m]
            with st.skeleton(height=280):
                intra_raw = get_intraday_raw(target_15m)

            daily_analysis = _analyze_daily(daily_raw)

            # Build ALL 7 Index / Commodity F&O setups
            special = {}
            missing_idx = []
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
                    special[name] = enrich_setup(name, a, lot_sizes, practice_capital, practice_risk_pct, strict_rules=strict_fno_rules, daily_ref=None)
                else:
                    missing_idx.append(name)

            # Start with ALL 218 Daily F&O stocks, then overlay live 15m analysis where available
            fno_all = {}
            series_fno = {}
            for sym, a in daily_analysis.items():
                fno_all[sym] = enrich_setup(sym, a, lot_sizes, practice_capital, practice_risk_pct, strict_rules=strict_fno_rules, daily_ref=None)
                series_fno[sym] = daily_raw[sym]

            for sym, df in intra_raw.items():
                try:
                    d = df.dropna(subset=["Close"]).copy()
                    d.index = d.index.tz_localize(IST) if d.index.tz is None else d.index.tz_convert(IST)
                    a = ind.analyze(d, intraday=True)
                except Exception:
                    a = None
                if a:
                    a["title"], a["unit"], a["step"] = sym, "stock", strike_step(a["price"])
                    fno_all[sym] = enrich_setup(sym, a, lot_sizes, practice_capital, practice_risk_pct, strict_rules=strict_fno_rules, daily_ref=daily_analysis.get(sym))
                    series_fno[sym] = df

            for name, df in idx_raw.items():
                series_fno[name] = df

            fno_combined = dict(special)
            fno_combined.update(fno_all)
            missing_fno = missing_idx + [s for s in symbols_all if s not in fno_all]

            render_mode(
                "fno",
                fno_combined,
                f"All {len(symbols_all)} NSE F&O stocks & {len(INDEXES)} indexes — ONE recommended Call/Put strike, Entry, SL, Target, Lots & Hold duration.",
                missing_syms=missing_fno,
                expected_count=len(symbols_all),
                special=special,
                top_n=top_n,
                min_abs_score=min_abs_score,
                series_lookup=series_fno,
            )


live_terminal()

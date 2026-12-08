"""
Stock & F&O signal scanner dashboard (Intraday 15m and F&O Swing Daily).
Multi-strategy buy/sell levels, indicator breakdown, interactive ECharts, and live news.
Practice and analysis tool only. Not investment advice. No orders are ever placed.
"""
import datetime as dt
import math

import pandas as pd
import streamlit as st

import config
import core

st.set_page_config(
    page_title="Stock & F&O signal scanner",
    page_icon=":material/candlestick_chart:",
    layout="wide",
    initial_sidebar_state="expanded",
)

VERDICT_BADGE = {
    "STRONG BUY": ":green-badge[:material/rocket_launch: STRONG BUY]",
    "BUY": ":green-badge[:material/trending_up: BUY]",
    "WATCH": ":orange-badge[:material/visibility: WATCH]",
    "SELL / AVOID": ":red-badge[:material/trending_down: SELL / AVOID]",
}

NEWS_BADGE = {
    "positive": ":green-badge[:material/newspaper: Positive news]",
    "negative": ":red-badge[:material/warning: Negative news]",
    "neutral": ":gray-badge[:material/newspaper: Neutral news]",
    "unknown": ":gray-badge[:material/help: News unavailable]",
}

ALL_STRATEGIES = [
    "VWAP Control",
    "Opening Range (ORB)",
    "50-DMA Primary Trend",
    "20-Day Breakout / Range",
    "EMA 9 / 21 Stack",
    "Supertrend (10, 3)",
    "MACD (12, 26, 9)",
    "RSI (14) Momentum",
    "ADX Trend Strength",
    "Volume & Bollinger",
]


# ------------------------------------------------------------ cached loaders
@st.cache_data(ttl="24h", max_entries=2, show_spinner=False)
def get_universe():
    return core.load_universe()


@st.cache_data(ttl="5m", max_entries=4, show_spinner=False)
def get_daily_analysis(symbols: tuple[str, ...]):
    raw = core.download(list(symbols), "6mo", "1d")
    return raw, core.analyze_swing(raw, core.now_ist())


@st.cache_data(ttl="2m", max_entries=8, show_spinner=False)
def get_intraday_analysis(symbols: tuple[str, ...]):
    raw = core.download(list(symbols), "5d", "15m")
    return core.analyze_intraday(raw, core.now_ist())


@st.cache_data(ttl="2m", max_entries=200, show_spinner=False)
def get_live_news(query: str, max_items: int = 8):
    return core.news_details(query, max_items=max_items)


# ------------------------------------------------------------ chart builders
def build_price_echarts(df: pd.DataFrame, detail: dict, mode: str) -> dict:
    """Build an Apache ECharts candlestick + overlay + buy/sell level spec."""
    summary = detail["summary"]
    d = df.copy()
    if getattr(d.index, "tz", None) is not None:
        d.index = d.index.tz_convert(core.IST).tz_localize(None)
    d = d.reset_index()
    time_col = d.columns[0]
    fmt = "%d %b %H:%M" if mode == "intraday" else "%d %b"
    d["label"] = pd.to_datetime(d[time_col]).dt.strftime(fmt)

    cols = ["label", "Open", "Close", "Low", "High", "ema9", "ema21", "supertrend"]
    if mode == "intraday":
        cols.append("vwap")
    else:
        cols.append("sma50")
    chart_df = d[cols].round(2)

    lows = [float(chart_df["Low"].min()), float(summary["stop_loss"])]
    highs = [float(chart_df["High"].max()), float(summary["target_2"])]
    lo = min(lows)
    hi = max(highs)
    pad = max((hi - lo) * 0.06, 0.5)

    mark_lines = [
        {"name": "Entry", "yAxis": float(summary["price"]), "lineStyle": {"type": "dashed", "width": 1.5}},
        {"name": "Stop loss", "yAxis": float(summary["stop_loss"]), "lineStyle": {"color": "#dc2626", "type": "dashed", "width": 1.8}},
        {"name": "Target 1", "yAxis": float(summary["target_1"]), "lineStyle": {"color": "#059669", "type": "dashed", "width": 1.8}},
        {"name": "Target 2", "yAxis": float(summary["target_2"]), "lineStyle": {"color": "#16a34a", "type": "dotted", "width": 1.8}},
    ]

    series = [
        {
            "type": "candlestick",
            "name": summary["symbol"],
            "encode": {"x": "label", "y": ["Open", "Close", "Low", "High"]},
            "itemStyle": {
                "color": "#059669",
                "color0": "#dc2626",
                "borderColor": "#059669",
                "borderColor0": "#dc2626",
            },
            "markLine": {
                "symbol": ["none", "none"],
                "label": {"position": "insideEndTop", "formatter": "{b}: Rs {c}"},
                "data": mark_lines,
            },
        },
        {
            "type": "line",
            "name": "EMA 9",
            "showSymbol": False,
            "smooth": False,
            "lineStyle": {"width": 1.5},
            "encode": {"x": "label", "y": "ema9"},
        },
        {
            "type": "line",
            "name": "EMA 21",
            "showSymbol": False,
            "smooth": False,
            "lineStyle": {"width": 1.5},
            "encode": {"x": "label", "y": "ema21"},
        },
        {
            "type": "line",
            "name": "Supertrend",
            "showSymbol": False,
            "lineStyle": {"width": 2, "type": "solid"},
            "encode": {"x": "label", "y": "supertrend"},
        },
    ]

    if mode == "intraday":
        series.append({
            "type": "line",
            "name": "VWAP",
            "showSymbol": False,
            "lineStyle": {"width": 2, "type": "dashed"},
            "encode": {"x": "label", "y": "vwap"},
        })
    else:
        series.append({
            "type": "line",
            "name": "50-DMA",
            "showSymbol": False,
            "lineStyle": {"width": 1.8, "type": "dashed"},
            "encode": {"x": "label", "y": "sma50"},
        })

    return {
        "tooltip": {"trigger": "axis", "axisPointer": {"type": "cross"}},
        "legend": {"top": 0},
        "grid": {"left": 56, "right": 24, "top": 36, "bottom": 68},
        "dataset": {"source": chart_df},
        "xAxis": {"type": "category", "boundaryGap": True},
        "yAxis": {
            "type": "value",
            "min": round(lo - pad, 2),
            "max": round(hi + pad, 2),
            "axisLabel": {"formatter": "Rs {value}"},
        },
        "dataZoom": [
            {"type": "inside", "start": 25, "end": 100},
            {"type": "slider", "bottom": 8, "height": 22, "start": 25, "end": 100},
        ],
        "series": series,
    }


def build_momentum_echarts(df: pd.DataFrame, mode: str) -> dict:
    """Build an Apache ECharts RSI & MACD momentum chart."""
    d = df.copy()
    if getattr(d.index, "tz", None) is not None:
        d.index = d.index.tz_convert(core.IST).tz_localize(None)
    d = d.reset_index()
    time_col = d.columns[0]
    fmt = "%d %b %H:%M" if mode == "intraday" else "%d %b"
    d["label"] = pd.to_datetime(d[time_col]).dt.strftime(fmt)
    mom_df = d[["label", "rsi", "macd", "macd_signal", "macd_hist"]].round(2)

    return {
        "tooltip": {"trigger": "axis"},
        "legend": {"top": 0},
        "grid": {"left": 48, "right": 52, "top": 34, "bottom": 30},
        "dataset": {"source": mom_df},
        "xAxis": {"type": "category"},
        "yAxis": [
            {"type": "value", "name": "RSI", "min": 0, "max": 100},
            {"type": "value", "name": "MACD"},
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
                "type": "bar",
                "name": "MACD Hist",
                "yAxisIndex": 1,
                "encode": {"x": "label", "y": "macd_hist"},
            },
            {
                "type": "line",
                "name": "MACD",
                "yAxisIndex": 1,
                "showSymbol": False,
                "encode": {"x": "label", "y": "macd"},
            },
            {
                "type": "line",
                "name": "Signal",
                "yAxisIndex": 1,
                "showSymbol": False,
                "encode": {"x": "label", "y": "macd_signal"},
            },
        ],
    }


# ------------------------------------------------------------ UI fragments & helpers
def select_symbol(state_key: str, symbol: str) -> None:
    st.session_state[state_key] = symbol


@st.fragment(run_every=f"{config.NEWS_REFRESH_SECONDS}s")
def render_live_news_panel(symbol: str):
    """Auto-refreshing live news & sentiment panel for the selected stock and market."""
    with st.container(border=True):
        with st.container(horizontal=True, vertical_alignment="center"):
            st.subheader("Live news & sentiment", icon=":material/newspaper:", anchor=False)
            feed_scope = st.segmented_control(
                "News feed scope",
                [f"{symbol} news", "NSE / Nifty market"],
                default=f"{symbol} news",
                required=True,
                key=f"news_scope_{symbol}",
                label_visibility="collapsed",
            )
            if st.button("", icon=":material/refresh:", key=f"refresh_news_{symbol}", help="Refresh live news"):
                get_live_news.clear()

        query = f"{symbol} share NSE" if feed_scope.startswith(symbol) else "NSE Nifty BankNifty India stock market"
        label, net_score, articles = get_live_news(query, max_items=8)
        st.markdown(f"{NEWS_BADGE[label]} · Net sentiment score: **{net_score:+d}** · Checked {core.now_ist().strftime('%H:%M:%S')} IST")

        if not articles:
            st.caption("No recent headlines found or news feed temporarily unreachable.")
            return

        for art in articles[:6]:
            tag = (
                ":green-badge[Positive]"
                if art["sentiment"] == "positive"
                else ":red-badge[Negative]"
                if art["sentiment"] == "negative"
                else ":gray-badge[Neutral]"
            )
            st.markdown(f"{tag} [{art['title']}]({art['link']})")
            meta = " · ".join(p for p in [art["source"], art["published"]] if p)
            if meta:
                st.caption(meta)


def render_signal_cards(mode: str, filtered_df: pd.DataFrame, sel_key: str):
    """Display top actionable buy setups in a clean 3-column card grid."""
    top_hits = filtered_df[filtered_df["verdict"].isin(["STRONG BUY", "BUY"])].head(6)
    st.subheader("Top buy setups", icon=":material/bolt:", anchor=False)
    if top_hits.empty:
        st.info(
            "No stocks currently match STRONG BUY / BUY under your active filters. "
            "Check the WATCH rows in the table below or adjust filters in the sidebar.",
            icon=":material/hourglass_empty:",
        )
        return

    with st.grid(3, gap="medium"):
        for _, row in top_hits.iterrows():
            sym = row["symbol"]
            news_lbl, _, _ = get_live_news(f"{sym} share NSE", max_items=5)
            with st.container(border=True, height="stretch"):
                with st.container(horizontal=True, vertical_alignment="center"):
                    st.markdown(f"**{sym}** · Rs {row['price']:.2f} ({row['change_pct']:+.2f}%)")
                    st.markdown(VERDICT_BADGE[row["verdict"]])
                st.markdown(f"Score **{int(row['score'])}%** ({int(row['strategy_count'])}/8 rules) · {NEWS_BADGE[news_lbl]}")
                st.table(
                    {
                        "Buy zone": f"Rs {row['buy_low']:.2f} - {row['buy_high']:.2f}",
                        "Stop loss (sell)": f"Rs {row['stop_loss']:.2f} ({row['sl_pct']:+.1f}%)",
                        "Target 1": f"Rs {row['target_1']:.2f} ({row['t1_pct']:+.1f}%)",
                        "Target 2": f"Rs {row['target_2']:.2f} ({row['t2_pct']:+.1f}%)",
                        "Risk : Reward": f"1 : {row['risk_reward']:.1f}",
                    },
                    border="horizontal",
                    alt=f"Buy zone, stop loss, and targets for {sym}",
                )
                st.caption("Matched: " + ", ".join(row["strategies"][:4]))
                st.space("stretch")
                st.button(
                    "Analyze stock & chart",
                    icon=":material/query_stats:",
                    key=f"{mode}_card_{sym}",
                    on_click=select_symbol,
                    args=(sel_key, sym),
                    width="stretch",
                )


def render_screener_table(mode: str, filtered_df: pd.DataFrame, sel_key: str):
    """Display interactive full-universe screener with sparklines, strategy tags, and inspect action."""
    st.subheader("All stocks & F&O signal screener", icon=":material/table_chart:", anchor=False)
    if filtered_df.empty:
        st.caption("No stocks match your current sidebar filters.")
        return

    table_df = filtered_df[[
        "symbol",
        "verdict",
        "score",
        "price",
        "change_pct",
        "buy_low",
        "stop_loss",
        "target_1",
        "target_2",
        "risk_reward",
        "rsi",
        "adx",
        "rel_volume",
        "supertrend",
        "strategies",
        "trend",
    ]].copy()
    table_df.insert(1, "inspect", ":material/query_stats: Inspect")

    click_key = f"{mode}_table_click"

    def on_inspect():
        click = st.session_state.get(click_key)
        if click is not None:
            row_idx = click["row"]
            if 0 <= row_idx < len(table_df):
                st.session_state[sel_key] = table_df.iloc[row_idx]["symbol"]

    st.dataframe(
        table_df,
        key=f"{mode}_screener_df",
        hide_index=True,
        width="stretch",
        height=380,
        alt=f"{mode} multi-strategy stock signal screener sorted by score and relative volume",
        column_config={
            "symbol": st.column_config.TextColumn("Symbol", pinned=True),
            "inspect": st.column_config.ButtonColumn(
                "Action",
                type="tertiary",
                on_click=on_inspect,
                key=click_key,
            ),
            "verdict": st.column_config.TextColumn("Signal"),
            "score": st.column_config.ProgressColumn(
                "Score",
                min_value=0,
                max_value=100,
                format="%d%%",
                color="auto",
            ),
            "price": st.column_config.NumberColumn("CMP (Rs)", format="%.2f"),
            "change_pct": st.column_config.NumberColumn("Chg %", format="%+.2f%%"),
            "buy_low": st.column_config.NumberColumn("Buy near", format="%.2f"),
            "stop_loss": st.column_config.NumberColumn("Stop loss", format="%.2f"),
            "target_1": st.column_config.NumberColumn("Target 1", format="%.2f"),
            "target_2": st.column_config.NumberColumn("Target 2", format="%.2f"),
            "risk_reward": st.column_config.NumberColumn("R:R", format="1 : %.1f"),
            "rsi": st.column_config.NumberColumn("RSI", format="%.1f"),
            "adx": st.column_config.NumberColumn("ADX", format="%.1f"),
            "rel_volume": st.column_config.NumberColumn("Rel Vol", format="%.2fx"),
            "supertrend": st.column_config.TextColumn("Supertrend"),
            "strategies": st.column_config.MultiselectColumn(
                "Matched strategies",
                options=ALL_STRATEGIES,
                color="auto",
            ),
            "trend": st.column_config.LineChartColumn("Recent trend", color="auto"),
        },
    )


def render_stock_deep_dive(mode: str, df_all: pd.DataFrame, frames: dict, details: dict, sel_key: str):
    """Render full buy/sell levels, ECharts candlestick & momentum charts, strategy checks, and live news."""
    st.subheader("Detailed stock analysis, levels & live news", icon=":material/analytics:", anchor=False)
    options = list(df_all["symbol"])
    if not options:
        st.caption("No symbols available for detailed view.")
        return

    if sel_key not in st.session_state or st.session_state[sel_key] not in options:
        st.session_state[sel_key] = options[0]

    pick = st.selectbox(
        "Choose or search stock symbol",
        options,
        key=sel_key,
    )
    detail = details[pick]
    s = detail["summary"]

    # Verdict header & action levels
    with st.container(border=True):
        with st.container(horizontal=True, vertical_alignment="center"):
            st.markdown(f"### {pick} · Rs {s['price']:.2f} ({s['change_pct']:+.2f}%)")
            st.markdown(f"{VERDICT_BADGE[s['verdict']]} · Strategy score **{s['score']}%** ({s['strategy_count']}/8 rules) · Risk:Reward **1 : {s['risk_reward']:.1f}**")

        with st.grid(4, gap="medium"):
            st.metric(
                "Buy zone (entry)",
                f"Rs {s['buy_low']:.2f} - {s['buy_high']:.2f}",
                f"CMP Rs {s['price']:.2f}",
                delta_color="off",
                border=True,
                height="stretch",
            )
            st.metric(
                "Stop loss (sell if falls)",
                f"Rs {s['stop_loss']:.2f}",
                f"{s['sl_pct']:+.2f}% risk",
                delta_color="normal",
                border=True,
                height="stretch",
            )
            st.metric(
                "Target 1 (book partial)",
                f"Rs {s['target_1']:.2f}",
                f"{s['t1_pct']:+.2f}%",
                delta_color="normal",
                border=True,
                height="stretch",
            )
            st.metric(
                "Target 2 (full exit)",
                f"Rs {s['target_2']:.2f}",
                f"{s['t2_pct']:+.2f}%",
                delta_color="normal",
                border=True,
                height="stretch",
            )

    # Interactive ECharts Candlestick + Indicators
    if pick in frames:
        st.echarts_chart(
            build_price_echarts(frames[pick], detail, mode),
            height=420,
            key=f"price_chart_{mode}_{pick}",
            alt=f"Candlestick and buy/sell indicator levels for {pick} showing EMA 9, EMA 21, Supertrend, entry, stop loss, and targets",
        )
        st.echarts_chart(
            build_momentum_echarts(frames[pick], mode),
            height=220,
            key=f"mom_chart_{mode}_{pick}",
            alt=f"RSI 14 and MACD momentum indicators for {pick}",
        )

    # Multi-strategy breakdown + Live News side by side
    left_col, right_col = st.columns([1.2, 1], gap="medium")

    with left_col:
        with st.container(border=True):
            st.subheader("All strategy & indicator checks", icon=":material/checklist:", anchor=False)
            checks_df = pd.DataFrame(detail["checks"])
            checks_df["pass_icon"] = checks_df["passed"].map({True: "✅ Pass", False: "—"})
            st.dataframe(
                checks_df[["strategy", "status", "pass_icon", "reading", "guidance"]],
                hide_index=True,
                width="stretch",
                alt=f"Strategy checklist for {pick} showing indicator status, readings, and buy/sell guidance",
                column_config={
                    "strategy": st.column_config.TextColumn("Strategy / Indicator", pinned=True),
                    "status": st.column_config.TextColumn("Bias"),
                    "pass_icon": st.column_config.TextColumn("Rule"),
                    "reading": st.column_config.TextColumn("Live reading"),
                    "guidance": st.column_config.TextColumn("Buy / sell rule"),
                },
            )

        with st.container(border=True):
            st.subheader("When to sell / exit triggers", icon=":material/logout:", anchor=False)
            for trigger in detail["exit_triggers"]:
                st.markdown(f":material/arrow_right: {trigger}")
            piv = detail["pivots"]
            st.caption(
                f"Floor pivots — S2: Rs {piv['s2']:.2f} · S1: Rs {piv['s1']:.2f} · "
                f"Pivot: Rs {piv['pivot']:.2f} · R1: Rs {piv['r1']:.2f} · R2: Rs {piv['r2']:.2f} · "
                f"ATR(14): Rs {s['atr']:.2f}"
            )

    with right_col:
        render_live_news_panel(pick)


def apply_filters(df: pd.DataFrame, verdicts: list[str], strategies: list[str], min_score: int) -> pd.DataFrame:
    if df.empty:
        return df
    out = df[df["score"] >= min_score]
    if verdicts:
        out = out[out["verdict"].isin(verdicts)]
    if strategies:
        req = set(strategies)
        out = out[out["strategies"].apply(lambda s: req.issubset(set(s)))]
    return out.reset_index(drop=True)


def render_mode_dashboard(mode: str, df_all: pd.DataFrame, frames: dict, details: dict,
                          verdicts: list[str], strategies: list[str], min_score: int):
    """Render summary metrics, top buy cards, full screener, and deep dive for a mode."""
    if df_all.empty:
        st.warning("No market data available right now. Click Refresh data in the sidebar or try again shortly.",
                   icon=":material/cloud_off:")
        return

    filtered = apply_filters(df_all, verdicts, strategies, min_score)
    sel_key = f"{mode}_selected_symbol"

    strong_n = int((df_all["verdict"] == "STRONG BUY").sum())
    buy_n = int((df_all["verdict"] == "BUY").sum())
    watch_n = int((df_all["verdict"] == "WATCH").sum())
    sell_n = int((df_all["verdict"] == "SELL / AVOID").sum())

    with st.grid(4, gap="medium"):
        st.metric("Stocks scanned", str(len(df_all)), f"{len(filtered)} matching filters", delta_color="off", border=True, height="stretch")
        st.metric("Strong buy / Buy", str(strong_n + buy_n), f"{strong_n} strong buy", delta_color="normal", border=True, height="stretch")
        st.metric("Watchlist setups", str(watch_n), "Forming / wait for confirmation", delta_color="off", border=True, height="stretch")
        st.metric("Sell / Avoid", str(sell_n), "Bearish trend or weak momentum", delta_color="off", border=True, height="stretch")

    render_signal_cards(mode, filtered, sel_key)
    render_screener_table(mode, filtered, sel_key)
    render_stock_deep_dive(mode, df_all, frames, details, sel_key)


def render_strategy_guide():
    """Explain every indicator, buy rule, sell rule, and risk disclaimer clearly."""
    st.subheader("How buy and sell indicators work", icon=":material/menu_book:", anchor=False)
    col1, col2 = st.columns(2, gap="medium")

    with col1:
        with st.container(border=True):
            st.markdown("### Intraday (15-minute candles)")
            st.markdown("""
- **VWAP Control:** Institutional fair price for the day. Buy setups require price above VWAP; exit if a 15-min candle closes below VWAP.
- **Opening Range Breakout (ORB):** Tracks the first 30-minute high/low (two 15m candles). Breaking above ORB High with volume signals momentum.
- **EMA 9 / 21 Stack:** Price > EMA 9 > EMA 21 shows clean short-term trend alignment.
- **Supertrend (10, 3):** Dynamic trend-following stop level. Stay long while green; exit immediately if price closes below it.
- **MACD (12, 26, 9) & RSI (14):** Confirms upward momentum (RSI 50–70, rising MACD histogram) without buying overextended spikes.
- **ADX (14) & Relative Volume:** ADX >= 20 (+DI > -DI) with >1.1x usual volume filters out sideways chop.
- **Timing rule:** Avoid fresh intraday buys in the first 15 minutes (9:15–9:30 IST) and after 14:45 IST; square off by 15:15 IST.
            """)

    with col2:
        with st.container(border=True):
            st.markdown("### F&O / Swing (Daily candles)")
            st.markdown("""
- **50-DMA & 20-DMA Trend:** Confirms the stock is in a healthy medium-term uptrend before taking F&O futures or option directional setups.
- **20-Day Breakout / Range:** Flags stocks breaking near or above their 20-day high or holding above the 20-day average.
- **ATR-Based Buy Zone, Stop Loss & Targets:** Uses ATR(14), Supertrend, and floor Pivots (`S1/R1/R2`) to size realistic Stop Loss and Target 1 / Target 2 levels with a minimum 1:2 target structure.
- **Live News Check:** Scans Google News India headlines for positive/negative keywords. Always inspect negative news warnings before entering any trade.
- **F&O reminder:** Indicator levels apply to the underlying NSE equity spot price. Before trading Futures or Options, verify lot liquidity, implied volatility (IV), option chain open interest, and earnings/expiry dates.
            """)

    st.warning(
        "Practice & technical analysis tool only. Free Yahoo Finance quotes are delayed ~15 minutes, "
        "news sentiment is keyword-based, and indicators are not financial advice.",
        icon=":material/info:",
    )


# ------------------------------------------------------------ sidebar (global filters)
symbols_all, universe_source = get_universe()

with st.sidebar:
    st.title("Scanner filters", icon=":material/tune:")
    st.caption(universe_source)

    verdict_filter = st.pills(
        "Signal filter",
        ["STRONG BUY", "BUY", "WATCH", "SELL / AVOID"],
        default=["STRONG BUY", "BUY", "WATCH"],
        selection_mode="multi",
        key="verdict_filter",
    )
    strategy_filter = st.multiselect(
        "Must pass strategies",
        ALL_STRATEGIES,
        default=[],
        key="strategy_filter",
        help="Show only stocks passing every selected strategy.",
    )
    min_score = st.slider(
        "Minimum strategy score (%)",
        min_value=0,
        max_value=100,
        value=0,
        step=12,
        key="min_score",
    )
    n_intraday = st.slider(
        "Intraday stocks to scan (most liquid)",
        min_value=10,
        max_value=100,
        value=40,
        step=5,
        key="n_intraday",
    )

    if st.button("Refresh all data", icon=":material/refresh:", type="primary", width="stretch"):
        get_daily_analysis.clear()
        get_intraday_analysis.clear()
        get_live_news.clear()
        st.rerun()

    st.caption("Prices via Yahoo Finance (~15m delayed). Live news via Google News RSS.")


# ------------------------------------------------------------ top header & live cadence
now = core.now_ist()
is_open = core.market_open(now)

with st.container(horizontal=True, vertical_alignment="center"):
    with st.container(gap=None):
        st.title("Stock & F&O signal scanner", icon=":material/candlestick_chart:", anchor=False)
        status_badge = ":green-badge[MARKET OPEN]" if is_open else ":gray-badge[MARKET CLOSED]"
        st.markdown(f"{status_badge} · Updated {now.strftime('%d %b %Y, %H:%M')} IST · Multi-strategy indicators & live news")
    refresh_choice = st.segmented_control(
        "Auto-refresh",
        ["Off", "1m", "3m", "5m"],
        default="3m",
        required=True,
        key="auto_refresh_rate",
    )

run_every = None if refresh_choice == "Off" else refresh_choice


# ------------------------------------------------------------ live scanner body
@st.fragment(run_every=run_every)
def live_scanner_tabs():
    tab_intra, tab_fno, tab_guide = st.tabs(
        [
            ":material/bolt: Intraday (15m)",
            ":material/trending_up: F&O / Swing (Daily)",
            ":material/menu_book: Strategy & Rules",
        ],
        on_change="rerun",
    )

    if tab_guide.open:
        with tab_guide:
            render_strategy_guide()
        return

    # Load daily analysis (shared to pick top liquid stocks for intraday & power F&O swing tab)
    with st.skeleton(height=420):
        daily_raw, (swing_df, swing_frames, swing_details) = get_daily_analysis(tuple(symbols_all))

    if not daily_raw:
        st.error(
            "Could not download NSE price data. Check your internet connection and click Refresh all data.",
            icon=":material/error:",
        )
        return

    if tab_fno.open:
        with tab_fno:
            if not is_open:
                st.caption("NSE market is closed (09:15–15:30 IST, Mon–Fri). Showing latest completed session signals.")
            render_mode_dashboard(
                "fno",
                swing_df,
                swing_frames,
                swing_details,
                verdict_filter,
                strategy_filter,
                min_score,
            )

    if tab_intra.open:
        with tab_intra:
            if is_open and (
                core.minutes_since_open(now) < config.NO_TRADE_FIRST_MINUTES
                or now.time() >= dt.time(*config.LAST_ENTRY)
            ):
                st.warning(
                    "Outside the prime intraday entry window (09:30–14:45 IST). Avoid chasing new intraday entries right now.",
                    icon=":material/schedule:",
                )
            elif not is_open:
                st.caption("NSE market is closed (09:15–15:30 IST, Mon–Fri). Showing the latest 15-minute session.")

            turnover = {
                s: float((d["Close"] * d["Volume"]).tail(20).mean())
                for s, d in daily_raw.items()
                if not d.empty
            }
            liquid = tuple(sorted(turnover, key=turnover.get, reverse=True)[:n_intraday])
            with st.skeleton(height=420):
                intra_df, intra_frames, intra_details = get_intraday_analysis(liquid)
            render_mode_dashboard(
                "intra",
                intra_df,
                intra_frames,
                intra_details,
                verdict_filter,
                strategy_filter,
                min_score,
            )


live_scanner_tabs()

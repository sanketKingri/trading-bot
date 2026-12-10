from datetime import datetime
import pandas as pd
import streamlit as st
from streamlit_autorefresh import st_autorefresh
import yfinance as yf
import indicators as ind

# 1. Must be the first Streamlit command
st.set_page_config(
    page_title="Live Intraday F&O Scanner",
    layout="wide",
)

# 2. Auto-refresh every 15 seconds for live intraday updates
st_autorefresh(interval=15 * 1000, key="intraday_live_refresh")

# 3. High-contrast dark colors so numbers are always sharp and visible (no invisible yellow)
st.markdown(
    """
    <style>
    [data-testid="stMetricValue"], [data-testid="stMetricDelta"] {
        color: #0F172A !important;
        font-weight: 700 !important;
    }
    </style>
    """,
    unsafe_allow_html=True,
)

st.title("Live Intraday F&O & Index Scanner")
st.caption(f"Live Intraday Data • Last updated: {datetime.now().strftime('%H:%M:%S IST')}")

SYMBOLS = {
    "SENSEX": "^BSESN",
    "NIFTY 50": "^NSEI",
    "BANK NIFTY": "^NSEBANK",
    "RELIANCE": "RELIANCE.NS",
    "HDFCBANK": "HDFCBANK.NS",
    "ICICIBANK": "ICICIBANK.NS",
    "INFY": "INFY.NS",
    "TCS": "TCS.NS",
    "SBIN": "SBIN.NS",
    "AXISBANK": "AXISBANK.NS",
    "BAJFINANCE": "BAJFINANCE.NS",
}


@st.cache_data(ttl=15, show_spinner=False)
def fetch_live_intraday(tickers: list[str]) -> pd.DataFrame:
    # Fast single batch download for all indices & stocks together
    return yf.download(
        tickers=tickers,
        period="1d",
        interval="1m",
        group_by="ticker",
        threads=True,
        progress=False,
    )


raw_data = fetch_live_intraday(list(SYMBOLS.values()))
rows = []

for name, ticker in SYMBOLS.items():
    if ticker in raw_data and not raw_data[ticker].empty:
        rows.append(ind.generate_fo_action(name, raw_data[ticker]))

if rows:
    summary_df = pd.DataFrame(rows)
    styled_df = (
        summary_df.style
        .set_properties(**{"color": "#0F172A", "font-weight": "600"})
        .map(ind.style_signal, subset=["F&O Action (What to Buy)"])
    )
    st.dataframe(styled_df, use_container_width=True, hide_index=True)
else:
    st.warning("No intraday data returned right now. Market may be closed or feed is loading.")
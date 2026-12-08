# ------------------------------------------------------------
# SETTINGS. You can change these numbers. Save the file, then
# restart the bot (or click Refresh in the dashboard).
# ------------------------------------------------------------

START_CAPITAL = 3000          # used only by legacy CLI/backtest defaults

# Intraday / baseline sell rules
STOP_LOSS_PCT = 0.01          # default 1% stop loss reference
TARGET_PCT = 0.02             # default 2% target reference
SQUARE_OFF = (15, 15)         # intraday square-off time (3:15 pm IST)

# Timing & risk limits (used by backtest.py & intraday timing alerts)
MAX_TRADES_PER_DAY = 3
RISK_PER_TRADE_PCT = 0.01
MAX_POSITION_PCT = 0.5
DAILY_LOSS_LIMIT_PCT = 0.03
NO_TRADE_FIRST_MINUTES = 15   # avoid first 15 minutes after 9:15 am open
LAST_ENTRY = (14, 45)         # avoid new intraday buys after 2:45 pm

# Baseline indicator parameters
MA_DAYS = 20                  # 20-period SMA
EMA_FAST = 9                  # fast EMA for momentum alignment
EMA_SLOW = 21                 # slow EMA for trend alignment
SMA_TREND = 50                # 50-period SMA for broader trend
RSI_DAYS = 14
RSI_MIN = 50                  # bullish RSI momentum lower bound
RSI_MAX = 70                  # bullish RSI momentum upper bound

# Multi-strategy indicator parameters
MACD_FAST = 12
MACD_SLOW = 26
MACD_SIGNAL = 9
BB_PERIOD = 20
BB_STD = 2.0
ATR_PERIOD = 14
ADX_PERIOD = 14
ADX_TREND_MIN = 20.0          # ADX >= 20 confirms trending conditions
SUPERTREND_PERIOD = 10
SUPERTREND_MULT = 3.0

# Costs (for backtest.py)
COST_PCT_PER_SIDE = 0.0005    # 0.05%

REFRESH_MINUTES = 5
NEWS_REFRESH_SECONDS = 120

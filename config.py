# ------------------------------------------------------------
# SETTINGS. You can change these numbers. Save the file, then
# restart the bot (close the black window and run run.bat again).
# ------------------------------------------------------------

START_CAPITAL = 3000          # dummy money in Rs (can also be reset from the dashboard sidebar)

# Sell rules
STOP_LOSS_PCT = 0.01          # sell if price falls 1% below buy price
TARGET_PCT = 0.02             # sell if price rises 2% above buy price
SQUARE_OFF = (15, 15)         # close every position at 3:15 pm

# Safety rules
MAX_TRADES_PER_DAY = 3
RISK_PER_TRADE_PCT = 0.01     # risk at most 1% of your money per trade
MAX_POSITION_PCT = 0.5        # never put more than 50% of your money in one stock
DAILY_LOSS_LIMIT_PCT = 0.03   # stop buying for the day if you are down 3%
NO_TRADE_FIRST_MINUTES = 15   # no buying in the first 15 minutes after 9:15 am
LAST_ENTRY = (14, 45)         # no new buys after 2:45 pm

# Buy rules
MA_DAYS = 20                  # price must be above its 20-day average
RSI_DAYS = 14
RSI_MIN = 50                  # RSI must be between 50 and 70
RSI_MAX = 70
# also: today's volume must be higher than the usual volume (see core.py)

# Costs (rough estimate of brokerage + taxes, per buy and per sell)
COST_PCT_PER_SIDE = 0.0005    # 0.05%

REFRESH_MINUTES = 10

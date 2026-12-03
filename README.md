# Paper Trading Bot

A learning project: an NSE stock scanner with a dummy-money (paper) trader and a simple dashboard.
**No real orders are ever placed. This is not investment advice.**

## What it does
- Scans the NSE F&O stock list with free Yahoo Finance data (about 15 minutes delayed)
- Buy rules: price above 20-day average, higher-than-usual volume, RSI between 50 and 70, news not negative
- Sell rules: +2% target, -1% stop loss, square-off at 3:15 pm
- Safety rules: max 3 trades a day, 1% risk per trade, daily loss limit
- Backtester ("time machine") that tests the rules on past years and gives an honest verdict
- Dashboard with BUY cards, SELL levels, trade history and charts, refreshing every 10 minutes

## Run it (Windows)
1. Install Python and tick "Add python.exe to PATH"
2. Double-click `run_backtest.bat` to test the rules on past data
3. Double-click `run.bat` to open the dashboard

## Files
- `app.py` dashboard
- `core.py` scanner, news check, dummy trader
- `backtest.py` the time machine
- `config.py` all the numbers

## Limits
Prices are delayed, the bot ignores market holidays, the news check is a simple word count, and past results do not promise future results.

PAPER TRADING BOT (dummy money only, no real orders)

FIRST TIME
1. Install Python from python.org. Tick "Add python.exe to PATH". Click Install Now.
2. Unzip this folder, for example into Documents.
3. Double-click run_backtest.bat   <- the "time machine". Read the HONEST VERDICT at the end.
4. Double-click run.bat            <- starts the dashboard in your browser.

EVERY DAY
- Double-click run.bat before 9:15 am. Keep the black window open all day.
- The dashboard refreshes itself every 10 minutes. You do not download anything.
- Buy signals tab = what to buy, with stop loss and target (where to sell).
- Open positions tab = what the bot "holds" and where it will sell.

FILES
config.py          all numbers (stop loss, target, max trades). Change them here.
core.py            scanner, news check, dummy trader
app.py             the dashboard
backtest.py        tests the rules on past years
stocks.txt         backup stock list
trades.csv         every dummy trade (created automatically)
paper_state.json   dummy account (created automatically)

IMPORTANT
- Prices are free and delayed about 15 minutes. Signals are late by that much.
- The bot does not know market holidays. On a holiday there is no new data.
- Judge the bot after 2-3 months of paper trading, not after a few days.
- This is for learning. It is not financial advice. Do not use money you cannot afford to lose.

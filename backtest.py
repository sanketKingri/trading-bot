"""
THE TIME MACHINE: tests the buy/sell rules on past prices.
Run:  python backtest.py            (default: 60 stocks, 5 years)
      python backtest.py 100 3      (100 stocks, 3 years)

Honest limits (please read):
- Uses daily prices only. If a day touches both the stop loss and the target, it assumes the stop loss came first.
- Uses today's F&O list for past years, which makes results look a little better than real life.
- The news rule cannot be tested on past data, so it is not included.
- Past results do not promise future results.
"""
import sys

import numpy as np
import pandas as pd

import config
import core


def run(max_stocks=60, years=5):
    symbols, source = core.load_universe()
    symbols = symbols[:max_stocks]
    print("Stock list:", source)
    print("Testing %d stocks over %d years. Please wait..." % (len(symbols), years))
    data = core.download(symbols, "%dy" % years, "1d")
    if not data:
        print("No data downloaded. Check your internet and try again.")
        return None

    trades = []
    cost = 2 * config.COST_PCT_PER_SIDE
    for sym, df in data.items():
        if len(df) < 60:
            continue
        d = df.copy()
        d["ma"] = d["Close"].rolling(config.MA_DAYS).mean()
        d["rsi"] = core.rsi(d["Close"], config.RSI_DAYS)
        d["avgvol"] = d["Volume"].rolling(config.MA_DAYS).mean().shift(1)
        d["relvol"] = d["Volume"] / d["avgvol"]
        d["sig"] = (d["Close"] > d["ma"]) & (d["relvol"] > 1) & d["rsi"].between(config.RSI_MIN, config.RSI_MAX)
        nxt = d.shift(-1)
        for i in np.where(d["sig"].values)[0]:
            if i + 1 >= len(d):
                continue
            o, h, l, c = nxt["Open"].iloc[i], nxt["High"].iloc[i], nxt["Low"].iloc[i], nxt["Close"].iloc[i]
            if not (o > 0):
                continue
            stop, target = o * (1 - config.STOP_LOSS_PCT), o * (1 + config.TARGET_PCT)
            if l <= stop:
                ret = -config.STOP_LOSS_PCT
            elif h >= target:
                ret = config.TARGET_PCT
            else:
                ret = (c - o) / o
            trades.append(dict(date=d.index[i + 1].date(), symbol=sym, ret=ret - cost, relvol=d["relvol"].iloc[i]))

    if not trades:
        print("The rules gave no trades in this period.")
        return None
    t = pd.DataFrame(trades).sort_values(["date", "relvol"], ascending=[True, False])
    t = t.groupby("date").head(config.MAX_TRADES_PER_DAY).sort_values("date").reset_index(drop=True)

    wins = t["ret"] > 0
    pnl_rs = t["ret"] * 1000                      # if you put Rs 1000 in each trade
    cum = pnl_rs.cumsum()
    drawdown = (cum.cummax() - cum).max()
    streak = worst = 0
    for w in wins:
        streak = 0 if w else streak + 1
        worst = max(worst, streak)
    gross_win, gross_loss = t.loc[wins, "ret"].sum(), -t.loc[~wins, "ret"].sum()

    print("\n=========== RESULT (after estimated costs) ===========")
    print("Number of trades        :", len(t))
    print("Win rate                : %.1f%%" % (100 * wins.mean()))
    print("Average per trade       : %.3f%%" % (100 * t["ret"].mean()))
    print("Profit if Rs 1000/trade : Rs %.0f in total" % pnl_rs.sum())
    print("Worst losing streak     : %d trades in a row" % worst)
    print("Biggest drop (Rs 1000/trade): Rs %.0f" % drawdown)
    if gross_loss > 0:
        print("Profit factor           : %.2f  (above 1.0 means winners beat losers)" % (gross_win / gross_loss))
    print("=======================================================")
    avg = t["ret"].mean()
    if avg <= 0:
        print("HONEST VERDICT: these rules LOST money in the past. Do NOT trade them. Change the rules and test again.")
    elif avg < 0.001:
        print("HONEST VERDICT: almost no edge after costs. Not good enough to trust.")
    else:
        print("VERDICT: rules made a small profit in the past. That is only a first check. Next, paper trade for 2-3 months.")
    t.to_csv("backtest_trades.csv", index=False)
    print("All trades saved in backtest_trades.csv")
    return t


if __name__ == "__main__":
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 60
    y = int(sys.argv[2]) if len(sys.argv) > 2 else 5
    run(n, y)

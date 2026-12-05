"""Giant v1 backtest: a $50 wallet that compounds its own profits.

Half the wallet: Trend (hold QQQ while it is above its 200-day average, else cash).
Half the wallet: Bounce-back (RSI2) across 8 stocks, up to 4 trades at once,
each trade gets 1/4 of that half. Fractional shares. Stock trades are free on
Alpaca; we still charge 0.05% per side for slippage.
"""
import pandas as pd

from backtest import STOCKS, load_daily, rsi, stats

START = 50.0
COST = 0.0005
SLOTS = 4


def build():
    closes = pd.DataFrame({s: load_daily(s)["close"] for s in STOCKS}).dropna()
    rets = closes.pct_change().fillna(0)
    sma200 = closes.rolling(200).mean()
    sma5 = closes.rolling(5).mean()
    r2 = closes.apply(lambda c: rsi(c, 2))

    trend_on = (closes["QQQ"] > sma200["QQQ"]).shift(1).fillna(False)
    trend_w, bounce_cash = START / 2, START / 2
    open_pos = {}  # symbol -> dollars invested
    history, trades, wins = [], 0, 0
    entry_px = {}

    for i, day in enumerate(closes.index):
        if i < 200:
            continue
        # 1) today's price moves
        if trend_on.iloc[i]:
            trend_w *= 1 + rets["QQQ"].iloc[i]
        for s in open_pos:
            open_pos[s] *= 1 + rets[s].iloc[i]
        # trend switch costs
        if i > 200 and trend_on.iloc[i] != trend_on.iloc[i - 1]:
            trend_w *= 1 - COST
        # 2) bounce-back exits at today's close
        for s in list(open_pos):
            if closes[s].iloc[i] > sma5[s].iloc[i]:
                trades += 1
                wins += closes[s].iloc[i] > entry_px[s]
                bounce_cash += open_pos.pop(s) * (1 - COST)
        # 3) bounce-back entries at today's close (most oversold first)
        pool = bounce_cash + sum(open_pos.values())
        cands = [s for s in STOCKS if s not in open_pos
                 and closes[s].iloc[i] > sma200[s].iloc[i] and r2[s].iloc[i] < 10]
        for s in sorted(cands, key=lambda s: r2[s].iloc[i]):
            if len(open_pos) >= SLOTS:
                break
            size = min(pool / SLOTS, bounce_cash)
            if size < 1:  # Alpaca minimum order is $1
                break
            bounce_cash -= size
            open_pos[s] = size * (1 - COST)
            entry_px[s] = closes[s].iloc[i]
        total = trend_w + bounce_cash + sum(open_pos.values())
        history.append((day, total))

    eq = pd.Series(dict(history))
    return eq, trades, wins, closes["QQQ"].iloc[200:]


if __name__ == "__main__":
    eq, trades, wins, qqq = build()
    daily = eq.pct_change().fillna(0)
    print("Giant v1:", stats(daily, trades, wins))
    print(f"$50 -> ${eq.iloc[-1]:.2f}  ({eq.index[0]} to {eq.index[-1]})")
    bh = qqq / qqq.iloc[0] * 50
    print("Buy & hold QQQ:", stats(qqq.pct_change().fillna(0)), f"$50 -> ${bh.iloc[-1]:.2f}")
    yearly = eq.groupby(pd.to_datetime(eq.index).year).last()
    prev = 50.0
    for y, v in yearly.items():
        print(f"  {y}: ${v:8.2f}  ({(v / prev - 1) * 100:+.1f}%)")
        prev = v

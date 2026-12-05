"""Giant v2 "aggressive" backtest vs v1, $50 wallet compounding.

TQQQ (3x QQQ) is simulated from QQQ: 3 x daily move minus its ~0.9%/yr fee.
(Real TQQQ also has borrowing costs, so real results would be slightly worse.)

v2a: whole wallet in 3x QQQ while QQQ is above its 200-day average, else cash.
v2b: half in v2a's rule, half in Bounce-back with only 2 slots (bigger bets).
"""
import pandas as pd

import giant_v1
from backtest import STOCKS, load_daily, rsi, stats

COST = 0.0005
FEE_DAILY = 0.009 / 252


def lev_trend(closes, frac=1.0):
    q = closes["QQQ"]
    on = (q > q.rolling(200).mean()).shift(1).fillna(False)
    r3 = 3 * q.pct_change().fillna(0) - FEE_DAILY
    switch = on.astype(int).diff().abs().fillna(0)
    return (on * r3 - switch * COST).iloc[200:]


def run_v2b(closes):
    rets = closes.pct_change().fillna(0)
    sma200, sma5 = closes.rolling(200).mean(), closes.rolling(5).mean()
    r2 = closes.apply(lambda c: rsi(c, 2))
    lt = lev_trend(closes)
    t_w, cash, pos, hist = 25.0, 25.0, {}, []
    for i, day in enumerate(closes.index):
        if i < 200:
            continue
        t_w *= 1 + lt.loc[day]
        for s in pos:
            pos[s] *= 1 + rets[s].iloc[i]
        for s in list(pos):
            if closes[s].iloc[i] > sma5[s].iloc[i]:
                cash += pos.pop(s) * (1 - COST)
        pool = cash + sum(pos.values())
        c = sorted([s for s in STOCKS if s not in pos and closes[s].iloc[i] > sma200[s].iloc[i]
                    and r2[s].iloc[i] < 10], key=lambda s: r2[s].iloc[i])
        for s in c:
            if len(pos) >= 2:
                break
            size = min(pool / 2, cash)
            if size < 1:
                break
            cash -= size
            pos[s] = size * (1 - COST)
        hist.append((day, t_w + cash + sum(pos.values())))
    return pd.Series(dict(hist))


def yearly(eq):
    out, prev = {}, 50.0
    for y, v in eq.groupby(pd.to_datetime(eq.index).year).last().items():
        out[y] = round((v / prev - 1) * 100, 1)
        prev = v
    return out


if __name__ == "__main__":
    closes = pd.DataFrame({s: load_daily(s)["close"] for s in STOCKS}).dropna()
    v1, *_ = giant_v1.build()
    v2a = 50 * (1 + lev_trend(closes)).cumprod()
    v2b = run_v2b(closes)
    qqq = closes["QQQ"].iloc[200:]
    bh = 50 * qqq / qqq.iloc[0]
    tbl = {}
    for name, eq in [("v1 safe", v1), ("v2a 3x trend", v2a), ("v2b 3x + big bounce", v2b), ("hold QQQ", bh)]:
        st = stats(eq.pct_change().fillna(0))
        print(f"{name:22s} $50 -> ${eq.iloc[-1]:8.2f}  yearly {st['yearly%']}%  worst drop {st['worst_drop%']}%  sharpe {st['sharpe']}")
        tbl[name] = yearly(eq)
    print(pd.DataFrame(tbl).to_string())

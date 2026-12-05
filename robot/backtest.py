"""Step 4: test the 5 "Infinity Stone" strategies on our saved prices.

Rules use the published default settings (no tuning to our data), so results
are an honest check. Trading costs are included. Long and short where noted.
Run:  python robot/backtest.py
"""
import numpy as np
import pandas as pd

DATA = "data"
STOCK_COST = 0.0005   # 0.05% per trade side (slippage + spread), stocks/ETFs
CRYPTO_COST = 0.0025  # 0.25% per side (Alpaca crypto fee + spread)
STOCKS = ["SPY", "QQQ", "AAPL", "MSFT", "NVDA", "AMZN", "TSLA", "META"]


# ---------- helpers ----------
def load_daily(sym):
    df = pd.read_csv(f"{DATA}/{sym}_1day.csv", parse_dates=["time"])
    df["date"] = df["time"].dt.tz_convert("America/New_York").dt.date
    return df.set_index("date")


def load_15m(sym):
    df = pd.read_csv(f"{DATA}/{sym}_15min.csv", parse_dates=["time"])
    df["time"] = df["time"].dt.tz_convert("America/New_York")
    df = df[(df["time"].dt.time >= pd.Timestamp("09:30").time()) &
            (df["time"].dt.time < pd.Timestamp("16:00").time())]
    df["date"] = df["time"].dt.date
    return df


def stats(daily_ret, trades=None, wins=None, periods=252):
    r = pd.Series(daily_ret).fillna(0)
    if len(r) == 0:
        return {}
    eq = (1 + r).cumprod()
    years = len(r) / periods
    cagr = eq.iloc[-1] ** (1 / years) - 1 if years > 0 else 0
    dd = (eq / eq.cummax() - 1).min()
    sharpe = r.mean() / r.std() * np.sqrt(periods) if r.std() > 0 else 0
    out = {"total%": round((eq.iloc[-1] - 1) * 100, 1), "yearly%": round(cagr * 100, 1),
           "worst_drop%": round(dd * 100, 1), "sharpe": round(sharpe, 2)}
    if trades is not None:
        out["trades"] = trades
        if wins is not None:
            out["win%"] = round(100 * wins / trades, 1) if trades else 0
    return out


def split(series):
    """Return (first half of history, second half) to check results hold up over time."""
    s = pd.Series(series)
    mid = len(s) // 2
    return s.iloc[:mid], s.iloc[mid:]


rows = []


def report(stone, sym, ret, trades=None, wins=None, bench=None, periods=252):
    a, b = split(ret)
    row = {"stone": stone, "symbol": sym, **stats(ret, trades, wins, periods),
           "sharpe_1st_half": stats(a, periods=periods).get("sharpe"),
           "sharpe_2nd_half": stats(b, periods=periods).get("sharpe")}
    if bench is not None:
        row["buy_hold_yearly%"] = stats(bench, periods=periods)["yearly%"]
        row["buy_hold_worst_drop%"] = stats(bench, periods=periods)["worst_drop%"]
        row["buy_hold_sharpe"] = stats(bench, periods=periods)["sharpe"]
    rows.append(row)


# ---------- Stone 1 & 5: trend (200-day average) ----------
def trend(sym, cost, sma=200):
    d = load_daily(sym)
    ret = d["close"].pct_change()
    pos = (d["close"] > d["close"].rolling(sma).mean()).astype(float).shift(1)  # decide at close, hold next day
    pos = pos.iloc[sma:]
    ret = ret.iloc[sma:]
    changes = pos.diff().abs().fillna(0)
    strat = pos * ret - changes * cost
    trades = int((pos.diff() == 1).sum())
    return strat, ret, trades


# ---------- Stone 2: RSI(2) bounce-back (Connors) ----------
def rsi(series, n):
    delta = series.diff()
    up = delta.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean()
    dn = (-delta.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
    return 100 - 100 / (1 + up / dn)


def rsi2(sym, cost=STOCK_COST):
    d = load_daily(sym)
    c = d["close"]
    sma200, sma5, r2 = c.rolling(200).mean(), c.rolling(5).mean(), rsi(c, 2)
    pos, holding, entry = [], 0, 0.0
    trades = wins = 0
    for i in range(len(c)):
        pos.append(holding)
        if i < 200:
            continue
        if not holding and c.iloc[i] > sma200.iloc[i] and r2.iloc[i] < 10:
            holding, entry = 1, c.iloc[i]
        elif holding and c.iloc[i] > sma5.iloc[i]:
            holding = 0
            trades += 1
            wins += c.iloc[i] > entry
    pos = pd.Series(pos, index=c.index).shift(-1).fillna(0)  # position held during the NEXT day
    ret = c.pct_change().shift(-1).fillna(0)
    changes = pos.diff().abs().fillna(0)
    strat = (pos * ret - changes * cost).iloc[200:]
    return strat, c.pct_change().iloc[200:], trades, wins


# ---------- Stone 3: opening range breakout (15-min version) ----------
def orb(sym, cost=STOCK_COST):
    df = load_15m(sym)
    out, trades, wins = {}, 0, 0
    for day, g in df.groupby("date"):
        g = g.sort_values("time")
        if len(g) < 20 or g["time"].iloc[0].time() != pd.Timestamp("09:30").time():
            continue
        first = g.iloc[0]
        if first["close"] == first["open"]:
            out[day] = 0.0
            continue
        side = 1 if first["close"] > first["open"] else -1
        entry = g.iloc[1]["open"]
        stop = first["low"] if side == 1 else first["high"]
        exit_px = g.iloc[-1]["close"]
        for _, bar in g.iloc[1:].iterrows():
            if side == 1 and bar["low"] <= stop:
                exit_px = stop
                break
            if side == -1 and bar["high"] >= stop:
                exit_px = stop
                break
        r = side * (exit_px / entry - 1) - 2 * cost
        out[day] = r
        trades += 1
        wins += r > 0
    s = pd.Series(out).sort_index()
    return s, trades, wins


# ---------- Stone 4: first half-hour predicts last half-hour ----------
def last_half_hour(sym, cost=STOCK_COST):
    df = load_15m(sym)
    daily_close = df.groupby("date")["close"].last()
    out, trades, wins = {}, 0, 0
    prev_close = None
    for day, g in df.groupby("date"):
        g = g.sort_values("time").set_index(g["time"].dt.strftime("%H:%M"))
        if prev_close is not None and {"09:45", "15:30", "15:45"} <= set(g.index):
            first_half = g.loc["09:45", "close"] / prev_close - 1  # prior close -> 10:00
            side = 1 if first_half > 0 else -1
            r = side * (g.loc["15:45", "close"] / g.loc["15:30", "open"] - 1) - 2 * cost
            out[day] = r
            trades += 1
            wins += r > 0
        prev_close = daily_close.loc[day]
    return pd.Series(out).sort_index(), trades, wins


def main():
    for sym in STOCKS:
        s, bh, t = trend(sym, STOCK_COST)
        report("1 trend 200d", sym, s, t, None, bh)
    for sym in ["BTCUSD", "ETHUSD"]:
        s, bh, t = trend(sym, CRYPTO_COST)
        report("5 crypto trend 200d", sym, s, t, None, bh, periods=365)
    for sym in STOCKS:
        s, bh, t, w = rsi2(sym)
        report("2 RSI2 bounce", sym, s, t, w, bh)
    for sym in STOCKS:
        s, t, w = orb(sym)
        report("3 morning breakout", sym, s, t, w)
    for sym in ["SPY", "QQQ"]:
        s, t, w = last_half_hour(sym)
        report("4 last half hour", sym, s, t, w)

    res = pd.DataFrame(rows)
    pd.set_option("display.width", 250)
    pd.set_option("display.max_columns", 30)
    print(res.to_string(index=False))
    res.to_csv("results/backtest_summary.csv", index=False)


if __name__ == "__main__":
    import os
    os.makedirs("results", exist_ok=True)
    main()

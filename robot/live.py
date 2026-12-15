"""Giant v1 daily robot - PAPER TRADING ONLY.

Runs a few minutes before the US market closes each weekday.
- Wallet: starts at $50 and only grows or shrinks with its own trades (compounding loop).
- Half: Trend - hold QQQ while QQQ is above its 200-day average.
- Half: Bounce-back (RSI2) - up to 4 dips at once across 8 stocks.
- Safety: paper server address fixed in code; never spends more than wallet cash;
  stops trading by itself if the wallet falls below $25.
State (wallet, holdings, trade log) is kept in state/ and saved back to GitHub.
"""
import csv
import json
import os
import sys
import time
from datetime import datetime, timedelta, timezone

import pandas as pd
import requests

PAPER_URL = "https://paper-api.alpaca.markets"  # fake money only. Never change this.
DATA_URL = "https://data.alpaca.markets"
STOCKS = ["SPY", "QQQ", "AAPL", "MSFT", "NVDA", "AMZN", "TSLA", "META"]
TREND_SYMBOL = "QQQ"  # the signal: is QQQ above its 200-day average?
MODE = os.environ.get("ROBOT_MODE", "v1")
# v1 (safe): trend half holds QQQ, bounce half uses 4 slots.
# v2 (aggressive): trend half holds TQQQ (3x QQQ), bounce half uses 2 bigger slots.
TREND_TRADE = {"v1": "QQQ", "v2": "TQQQ"}[MODE]
SLOTS = {"v1": 4, "v2": 2}[MODE]
START_WALLET = 50.0
STOP_BELOW = 25.0
STATE = f"state/{MODE}_wallet.json"
LOG = f"state/{MODE}_trades.csv"
H = {"APCA-API-KEY-ID": os.environ.get("ALPACA_API_KEY", ""),
     "APCA-API-SECRET-KEY": os.environ.get("ALPACA_SECRET_KEY", "")}


def api(method, path, base=PAPER_URL, **kw):
    r = requests.request(method, base + path, headers=H, timeout=30, **kw)
    if r.status_code >= 400:
        raise RuntimeError(f"{method} {path} -> {r.status_code}: {r.text}")
    return r.json() if r.text else {}


def load_state():
    if os.path.exists(STATE):
        return json.load(open(STATE))
    return {"cash": START_WALLET, "trend_qty": 0.0, "bounce": {}, "last_run": None, "stopped": False}


def save_state(s):
    os.makedirs("state", exist_ok=True)
    json.dump(s, open(STATE, "w"), indent=2)


def log_trade(side, sym, qty, price, sleeve, note=""):
    new = not os.path.exists(LOG)
    with open(LOG, "a", newline="") as f:
        w = csv.writer(f)
        if new:
            w.writerow(["time_utc", "side", "symbol", "qty", "price", "dollars", "sleeve", "note"])
        w.writerow([datetime.now(timezone.utc).isoformat(timespec="seconds"), side, sym,
                    round(qty, 6), round(price, 4), round(qty * price, 2), sleeve, note])
    print(f"{side.upper():4s} {sym:5s} qty={qty:.6f} @ {price:.2f} (${qty * price:.2f}) [{sleeve}] {note}")


def history(sym):
    end = (datetime.now(timezone.utc) - timedelta(minutes=20)).isoformat()
    start = (datetime.now(timezone.utc) - timedelta(days=450)).date().isoformat()
    j = api("GET", f"/v2/stocks/{sym}/bars", base=DATA_URL,
            params={"timeframe": "1Day", "start": start, "end": end, "adjustment": "all",
                    "feed": "sip", "limit": 10000})
    bars = j.get("bars") or []
    s = pd.Series({b["t"][:10]: b["c"] for b in bars})
    today = datetime.now(timezone.utc).date().isoformat()
    live = api("GET", f"/v2/stocks/{sym}/trades/latest", base=DATA_URL, params={"feed": "iex"})["trade"]["p"]
    s.loc[today] = live  # today's price so far stands in for today's close
    return s


def rsi2(c):
    d = c.diff()
    up = d.clip(lower=0).ewm(alpha=0.5, adjust=False).mean()
    dn = (-d.clip(upper=0)).ewm(alpha=0.5, adjust=False).mean()
    return float((100 - 100 / (1 + up / dn)).iloc[-1])


def order(side, sym, qty=None, notional=None):
    body = {"symbol": sym, "side": side, "type": "market", "time_in_force": "day"}
    if notional is not None:
        body["notional"] = f"{notional:.2f}"
    else:
        body["qty"] = f"{int(qty * 1e6) / 1e6:.6f}"  # round DOWN so we never sell more than we hold
    o = api("POST", "/v2/orders", json=body)
    for _ in range(30):
        o = api("GET", f"/v2/orders/{o['id']}")
        if o["status"] == "filled":
            return float(o["filled_qty"]), float(o["filled_avg_price"])
        if o["status"] in ("canceled", "rejected", "expired"):
            raise RuntimeError(f"order {side} {sym} {o['status']}")
        time.sleep(2)
    api("DELETE", f"/v2/orders/{o['id']}")
    raise RuntimeError(f"order {side} {sym} not filled in time")


def main():
    if not H["APCA-API-KEY-ID"]:
        sys.exit("Missing keys.")
    force = os.environ.get("FORCE_RUN") == "1"
    clock = api("GET", "/v2/clock")
    now = datetime.fromisoformat(clock["timestamp"].replace("Z", "+00:00"))
    close = datetime.fromisoformat(clock["next_close"].replace("Z", "+00:00"))
    mins_left = (close - now).total_seconds() / 60
    state = load_state()
    today = now.date().isoformat()

    if not clock["is_open"]:
        print("Market closed. Nothing to do.")
        return
    if not force and mins_left > 35:
        print(f"{mins_left:.0f} min to close - too early, waiting for the run near the close.")
        return
    if state["last_run"] == today:
        print("Already traded today.")
        return
    if state["stopped"]:
        print("Robot is stopped (wallet fell below safety limit). No trades.")
        return

    prices = {s: history(s) for s in set(STOCKS) | {TREND_TRADE}}
    last = {s: float(p.iloc[-1]) for s, p in prices.items()}

    # Wallet value right now
    bounce_val = sum(pos["qty"] * last[s] for s, pos in state["bounce"].items())
    wallet = state["cash"] + state["trend_qty"] * last[TREND_TRADE] + bounce_val
    print(f"[{MODE}] Wallet before trading: ${wallet:.2f} (cash ${state['cash']:.2f})")
    if wallet < STOP_BELOW:
        state["stopped"] = True
        save_state(state)
        print("Wallet below safety limit - stopping the robot.")
        return

    # ---- Bounce-back exits: price closed above its 5-day average ----
    for s in list(state["bounce"]):
        if last[s] > prices[s].tail(5).mean():
            pos = state["bounce"].pop(s)
            q, px = order("sell", s, qty=pos["qty"])
            state["cash"] += q * px
            log_trade("sell", s, q, px, "bounce", f"entry {pos['entry']:.2f}")

    # ---- Trend half: target = half the wallet in QQQ if above 200-day average ----
    qqq = prices[TREND_SYMBOL]
    trend_on = last[TREND_SYMBOL] > qqq.tail(200).mean()
    trend_val = state["trend_qty"] * last[TREND_TRADE]
    if not trend_on and state["trend_qty"] > 0:
        q, px = order("sell", TREND_TRADE, qty=state["trend_qty"])
        state["cash"] += q * px
        state["trend_qty"] = 0.0
        log_trade("sell", TREND_TRADE, q, px, "trend", "fell below 200-day average")
    elif trend_on and state["trend_qty"] == 0:
        amount = min(wallet / 2, state["cash"])
        if amount >= 1:
            q, px = order("buy", TREND_TRADE, notional=amount)
            state["cash"] -= q * px
            state["trend_qty"] = q
            log_trade("buy", TREND_TRADE, q, px, "trend", "above 200-day average")
    print(f"Trend: QQQ {'ABOVE' if trend_on else 'below'} 200-day average (holding ${trend_val:.2f})")

    # ---- Bounce-back entries: uptrend + RSI2 under 10, most oversold first ----
    pool = wallet / 2
    cands = []
    for s in STOCKS:
        if s in state["bounce"]:
            continue
        p = prices[s]
        r = rsi2(p)
        print(f"  {s:5s} RSI2={r:5.1f} uptrend={last[s] > p.tail(200).mean()}")
        if last[s] > p.tail(200).mean() and r < 10:
            cands.append((r, s))
    for r, s in sorted(cands):
        if len(state["bounce"]) >= SLOTS:
            break
        amount = min(pool / SLOTS, state["cash"])
        if amount < 1:
            break
        q, px = order("buy", s, notional=amount)
        state["cash"] -= q * px
        state["bounce"][s] = {"qty": q, "entry": px}
        log_trade("buy", s, q, px, "bounce", f"RSI2 {r:.1f}")

    state["last_run"] = today
    save_state(state)
    bounce_val = sum(pos["qty"] * last[s] for s, pos in state["bounce"].items())
    wallet = state["cash"] + state["trend_qty"] * last[TREND_TRADE] + bounce_val
    print(f"Wallet after trading: ${wallet:.2f} (cash ${state['cash']:.2f})")


if __name__ == "__main__":
    main()

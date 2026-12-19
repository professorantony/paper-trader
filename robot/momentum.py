"""v5 Momentum - PAPER ONLY, own $50 wallet. The bold robot.

Rule (classic "momentum", Jegadeesh & Titman 1993):
- Once a week (first trading day), rank ~150 US stocks by their gain over the
  last 3 months (skipping the most recent week).
- Hold the top 5, equal money in each. Sell anything that dropped out of the top 5.
- No market-danger filter: it is always invested. Big swings expected.
Runs from the daily near-close job; does nothing on other days of the week.
"""
import csv
import json
import os
import sys
import time
from datetime import datetime, timedelta, timezone

import requests

sys.path.insert(0, os.path.dirname(__file__))
from fetch_research import UNIVERSE  # noqa: E402

PAPER_URL = "https://paper-api.alpaca.markets"  # fake money only. Never change this.
DATA_URL = "https://data.alpaca.markets"
TOP_N, LOOK, SKIP = 5, 63, 5
START_WALLET, STOP_BELOW = 50.0, 20.0
STATE, LOG = "state/v5_wallet.json", "state/v5_trades.csv"
# Symbols other robots trade; v5 never touches these so positions can't get mixed up.
OTHER_ROBOTS = {"SPY", "QQQ", "TQQQ", "AAPL", "MSFT", "NVDA", "AMZN", "TSLA", "META", "TSLL"}
H = {"APCA-API-KEY-ID": os.environ.get("ALPACA_API_KEY", ""),
     "APCA-API-SECRET-KEY": os.environ.get("ALPACA_SECRET_KEY", "")}


def api(method, path, base=PAPER_URL, **kw):
    for _ in range(5):
        r = requests.request(method, base + path, headers=H, timeout=60, **kw)
        if r.status_code == 429:
            time.sleep(5)
            continue
        if r.status_code >= 400:
            raise RuntimeError(f"{method} {path} -> {r.status_code}: {r.text}")
        return r.json() if r.text else {}
    raise RuntimeError("rate limited")


def log(side, sym, qty, px, note):
    new = not os.path.exists(LOG)
    with open(LOG, "a", newline="") as f:
        w = csv.writer(f)
        if new:
            w.writerow(["time_utc", "side", "symbol", "qty", "price", "dollars", "note"])
        w.writerow([datetime.now(timezone.utc).isoformat(timespec="seconds"), side, sym,
                    round(qty, 6), round(px, 4), round(qty * px, 2), note])
    print(f"{side.upper():4s} {sym:5s} {qty:.6f} @ {px:.2f} (${qty * px:.2f}) {note}")


def order(side, sym, qty=None, notional=None):
    body = {"symbol": sym, "side": side, "type": "market", "time_in_force": "day"}
    body.update({"notional": f"{notional:.2f}"} if notional else {"qty": f"{int(qty * 1e6) / 1e6:.6f}"})
    o = api("POST", "/v2/orders", json=body)
    for _ in range(30):
        o = api("GET", f"/v2/orders/{o['id']}")
        if o["status"] == "filled":
            return float(o["filled_qty"]), float(o["filled_avg_price"])
        if o["status"] in ("canceled", "rejected", "expired"):
            raise RuntimeError(f"{side} {sym} {o['status']}")
        time.sleep(2)
    raise RuntimeError(f"{side} {sym} not filled")


def closes(symbols):
    start = (datetime.now(timezone.utc) - timedelta(days=140)).date().isoformat()
    end = (datetime.now(timezone.utc) - timedelta(minutes=20)).isoformat()
    out, token = {s: [] for s in symbols}, None
    while True:
        p = {"symbols": ",".join(symbols), "timeframe": "1Day", "start": start, "end": end,
             "adjustment": "all", "feed": "sip", "limit": 10000}
        if token:
            p["page_token"] = token
        j = api("GET", "/v2/stocks/bars", base=DATA_URL, params=p)
        for s, bars in (j.get("bars") or {}).items():
            out[s].extend(b["c"] for b in bars)
        token = j.get("next_page_token")
        if not token:
            return out


def latest(sym):
    return float(api("GET", f"/v2/stocks/{sym}/trades/latest", base=DATA_URL, params={"feed": "iex"})["trade"]["p"])


def main():
    if not H["APCA-API-KEY-ID"]:
        sys.exit("Missing keys.")
    os.makedirs("state", exist_ok=True)
    state = json.load(open(STATE)) if os.path.exists(STATE) else {"cash": START_WALLET, "hold": {}, "last_week": None}
    clock = api("GET", "/v2/clock")
    if not clock["is_open"]:
        return print("v5: market closed.")
    mins_left = (datetime.fromisoformat(clock["next_close"].replace("Z", "+00:00")) -
                 datetime.fromisoformat(clock["timestamp"].replace("Z", "+00:00"))).total_seconds() / 60
    if mins_left > 35 and os.environ.get("FORCE_RUN") != "1":
        return print("v5: too early.")
    week = datetime.now(timezone.utc).strftime("%G-W%V")
    if state["last_week"] == week:
        return print("v5: already rebalanced this week.")

    universe = [s for s in UNIVERSE if s not in OTHER_ROBOTS]
    data = {}
    for i in range(0, len(universe), 50):
        data.update(closes(universe[i:i + 50]))
    mom = {s: c[-1 - SKIP] / c[-1 - SKIP - LOOK] - 1 for s, c in data.items() if len(c) > LOOK + SKIP + 1}
    top = sorted(mom, key=mom.get, reverse=True)[:TOP_N]
    print("v5 top 5 by 3-month gain:", ", ".join(f"{s} {mom[s] * 100:+.0f}%" for s in top))

    value = state["cash"] + sum(q * latest(s) for s, q in state["hold"].items())
    print(f"v5 wallet before: ${value:.2f}")
    if value < STOP_BELOW:
        return print("v5 stopped: wallet under safety limit.")

    for s in list(state["hold"]):
        if s not in top:
            q, px = order("sell", s, qty=state["hold"].pop(s))
            state["cash"] += q * px
            log("sell", s, q, px, "dropped out of top 5")
    per = value / TOP_N
    for s in top:
        if s in state["hold"]:
            continue
        amt = min(per, state["cash"])
        if amt < 1:
            break
        q, px = order("buy", s, notional=amt)
        state["cash"] -= q * px
        state["hold"][s] = q
        log("buy", s, q, px, f"top 5 momentum ({mom[s] * 100:+.0f}% in 3 months)")
    state["last_week"] = week
    json.dump(state, open(STATE, "w"), indent=2)
    print(f"v5 holding: {', '.join(state['hold'])}; cash ${state['cash']:.2f}")


if __name__ == "__main__":
    main()

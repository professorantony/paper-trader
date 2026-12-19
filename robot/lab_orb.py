"""v3 Lab - Tesla morning breakout, PAPER ONLY, own $50 wallet.

Rule (long only - $50 can't short Tesla):
- Look at Tesla's first 15 minutes (9:30-9:45 New York time).
- If it closed UP, buy at ~9:45 with the whole wallet.
- Safety exit: sell if the price drops below that first-15-minute low.
- Otherwise sell just before the day ends. Never holds overnight.
If the first 15 minutes closed DOWN, no trade today.
This script runs one long watch session per trading day.
"""
import csv
import json
import os
import sys
import time
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import requests

PAPER_URL = "https://paper-api.alpaca.markets"  # fake money only. Never change this.
DATA_URL = "https://data.alpaca.markets"
LAB = os.environ.get("LAB_MODE", "v3")
SYM = {"v3": "TSLA", "v4": "TSLL"}[LAB]  # v4 = same rule on TSLL (2x Tesla), more aggressive
NY = ZoneInfo("America/New_York")
STATE = f"state/{LAB}_wallet.json"
LOG = f"state/{LAB}_trades.csv"
START_WALLET, STOP_BELOW = 50.0, 25.0
MAX_RUN_SECONDS = 5 * 3600 + 50 * 60  # GitHub stops jobs at 6 hours
H = {"APCA-API-KEY-ID": os.environ.get("ALPACA_API_KEY", ""),
     "APCA-API-SECRET-KEY": os.environ.get("ALPACA_SECRET_KEY", "")}
T0 = time.time()


def api(method, path, base=PAPER_URL, **kw):
    r = requests.request(method, base + path, headers=H, timeout=30, **kw)
    if r.status_code >= 400:
        raise RuntimeError(f"{method} {path} -> {r.status_code}: {r.text}")
    return r.json() if r.text else {}


def ny_now():
    return datetime.now(NY)


def price():
    return float(api("GET", f"/v2/stocks/{SYM}/trades/latest", base=DATA_URL, params={"feed": "iex"})["trade"]["p"])


def log(side, qty, px, note):
    new = not os.path.exists(LOG)
    os.makedirs("state", exist_ok=True)
    with open(LOG, "a", newline="") as f:
        w = csv.writer(f)
        if new:
            w.writerow(["time_ny", "side", "symbol", "qty", "price", "dollars", "note"])
        w.writerow([ny_now().isoformat(timespec="seconds"), side, SYM, round(qty, 6), round(px, 4), round(qty * px, 2), note])
    print(f"{ny_now():%H:%M:%S} {side.upper()} {SYM} qty={qty:.6f} @ {px:.2f} - {note}")


def order(side, qty=None, notional=None):
    body = {"symbol": SYM, "side": side, "type": "market", "time_in_force": "day"}
    body.update({"notional": f"{notional:.2f}"} if notional else {"qty": f"{int(qty * 1e6) / 1e6:.6f}"})  # qty rounded DOWN
    o = api("POST", "/v2/orders", json=body)
    for _ in range(30):
        o = api("GET", f"/v2/orders/{o['id']}")
        if o["status"] == "filled":
            return float(o["filled_qty"]), float(o["filled_avg_price"])
        if o["status"] in ("canceled", "rejected", "expired"):
            raise RuntimeError(f"order {o['status']}")
        time.sleep(2)
    raise RuntimeError("order not filled")


def wait_until(hh, mm):
    while True:
        n = ny_now()
        if (n.hour, n.minute) >= (hh, mm):
            return
        time.sleep(20)


def main():
    if not H["APCA-API-KEY-ID"]:
        sys.exit("Missing keys.")
    clock = api("GET", "/v2/clock")
    today = ny_now().date().isoformat()
    state = json.load(open(STATE)) if os.path.exists(STATE) else {"cash": START_WALLET, "last_run": None, "stopped": False}
    if state["last_run"] == today:
        return print("Already ran today.")
    if state["stopped"] or state["cash"] < STOP_BELOW:
        return print("Lab robot stopped (wallet under $25).")
    cal = api("GET", "/v2/calendar", params={"start": today, "end": today})
    if not cal or cal[0]["date"] != today:
        return print("Market closed today.")
    close_h, close_m = map(int, cal[0]["close"].split(":"))

    n = ny_now()
    if (n.hour, n.minute) < (7, 0):
        return print("Too early (a later start slot will handle today).")
    if (n.hour, n.minute) > (10, 15):
        return print("Too late to enter a morning breakout today - skipping.")
    state["last_run"] = today
    json.dump(state, open(STATE, "w"), indent=2)

    wait_until(9, 46)
    bars = api("GET", f"/v2/stocks/{SYM}/bars", base=DATA_URL,
               params={"timeframe": "15Min", "start": ny_now().replace(hour=9, minute=30, second=0, microsecond=0).isoformat(),
                       "limit": 1, "feed": "iex"})["bars"]
    if not bars:
        return print("No first bar data - skipping today.")
    first = bars[0]
    print(f"First 15 min: open {first['o']:.2f} close {first['c']:.2f} low {first['l']:.2f}")
    if first["c"] <= first["o"]:
        return print("First 15 minutes closed DOWN - no trade today (we only buy breakouts up).")

    qty, entry = order("buy", notional=state["cash"])
    state["cash"] -= qty * entry
    log("buy", qty, entry, f"breakout up; safety exit below {first['l']:.2f}")
    json.dump(state, open(STATE, "w"), indent=2)

    exit_note = "end of day"
    capped = False
    stop_h, stop_m = (close_h, close_m - 5) if close_m >= 5 else (close_h - 1, close_m + 55)
    while True:
        n = ny_now()
        if (n.hour, n.minute) >= (stop_h, stop_m):
            break
        if time.time() - T0 > MAX_RUN_SECONDS:
            capped = True
            break
        p = price()
        if p <= first["l"]:
            exit_note = f"safety exit: price {p:.2f} fell below {first['l']:.2f}"
            break
        time.sleep(30)

    if capped:
        state["open_qty"], state["open_entry"] = qty, entry
        json.dump(state, open(STATE, "w"), indent=2)
        return print("Watch time limit reached - position left open; the near-close robot will sell it.")
    q, px = order("sell", qty=qty)
    state["cash"] += q * px
    pnl = q * px - qty * entry
    log("sell", q, px, f"{exit_note}; result {'+' if pnl >= 0 else ''}${pnl:.2f}")
    json.dump(state, open(STATE, "w"), indent=2)
    print(f"Wallet now: ${state['cash']:.2f}")


def close_open():
    """Called by the near-close robot: sell any Lab position still open."""
    if not os.path.exists(STATE):
        return
    state = json.load(open(STATE))
    qty = state.pop("open_qty", 0)
    if not qty and LAB == "v4":
        # TSLL is only ever held by v4, so any TSLL position left over (e.g. a failed sell) is v4's.
        try:
            pos = api("GET", f"/v2/positions/{SYM}")
        except RuntimeError:
            pos = None
        if pos and float(pos["qty"]) >= 0.000001:  # ignore tiny leftover "dust" from rounding down
            qty, state["open_entry"] = float(pos["qty"]), float(pos["avg_entry_price"])
            print(f"Lab v4: found leftover {qty} {SYM} - selling it.")
    if not qty:
        return print("Lab: nothing open.")
    entry = state.pop("open_entry")
    q, px = order("sell", qty=qty)
    state["cash"] += q * px
    pnl = q * px - qty * entry
    log("sell", q, px, f"end of day (near-close robot); result {'+' if pnl >= 0 else ''}${pnl:.2f}")
    json.dump(state, open(STATE, "w"), indent=2)


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "close":
        close_open()
    else:
        main()

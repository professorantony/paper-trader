"""v6 Moonshot - PAPER ONLY, own $50 wallet. Lottery-ticket options.

Rule:
- Each Monday near the close, spend up to 20% of the wallet (at least $5) on ONE
  Tesla call option that expires this Friday: the lowest strike (closest to
  winning) whose price fits the budget. Options control 100 shares, so with a
  small wallet only far "out of the money" contracts fit - real lottery tickets.
- Sell it on expiry day near the close (never let it be exercised).
Most weeks the ticket expires worthless; rarely it pays 10x-100x.
"""
import csv
import json
import os
import sys
import time
from datetime import date, datetime, timedelta, timezone

import requests

PAPER_URL = "https://paper-api.alpaca.markets"  # fake money only. Never change this.
DATA_URL = "https://data.alpaca.markets"
UNDER, BET, MIN_BET = "TSLA", 0.20, 5.0  # 20% per week gave the best 100x odds in testing
STATE, LOG = "state/v6_wallet.json", "state/v6_trades.csv"
H = {"APCA-API-KEY-ID": os.environ.get("ALPACA_API_KEY", ""),
     "APCA-API-SECRET-KEY": os.environ.get("ALPACA_SECRET_KEY", "")}


def api(method, path, base=PAPER_URL, **kw):
    r = requests.request(method, base + path, headers=H, timeout=60, **kw)
    if r.status_code >= 400:
        raise RuntimeError(f"{method} {path} -> {r.status_code}: {r.text}")
    return r.json() if r.text else {}


def log(side, sym, px, note):
    new = not os.path.exists(LOG)
    with open(LOG, "a", newline="") as f:
        w = csv.writer(f)
        if new:
            w.writerow(["time_utc", "side", "contract", "contracts", "price_per_share", "dollars", "note"])
        w.writerow([datetime.now(timezone.utc).isoformat(timespec="seconds"), side, sym, 1, px, round(px * 100, 2), note])
    print(f"{side.upper()} 1x {sym} @ {px} (${px * 100:.2f}) {note}")


def fill(o):
    for _ in range(30):
        o = api("GET", f"/v2/orders/{o['id']}")
        if o["status"] == "filled":
            return float(o["filled_avg_price"])
        if o["status"] in ("canceled", "rejected", "expired"):
            raise RuntimeError(f"option order {o['status']}")
        time.sleep(2)
    api("DELETE", f"/v2/orders/{o['id']}")
    return None


def main():
    if not H["APCA-API-KEY-ID"]:
        sys.exit("Missing keys.")
    os.makedirs("state", exist_ok=True)
    s = json.load(open(STATE)) if os.path.exists(STATE) else {"cash": 50.0, "held": None, "last_week": None}
    clock = api("GET", "/v2/clock")
    if not clock["is_open"]:
        return print("v6: market closed.")
    left = (datetime.fromisoformat(clock["next_close"].replace("Z", "+00:00")) -
            datetime.fromisoformat(clock["timestamp"].replace("Z", "+00:00"))).total_seconds() / 60
    if left > 35:
        return print("v6: too early.")
    today = date.fromisoformat(clock["timestamp"][:10])

    # 1) Sell a held ticket on (or after) its expiry day
    if s["held"] and date.fromisoformat(s["held"]["exp"]) <= today:
        sym = s["held"]["symbol"]
        try:
            pos = api("GET", f"/v2/positions/{sym}")
            q = api("GET", "/v1beta1/options/quotes/latest", base=DATA_URL, params={"symbols": sym, "feed": "indicative"})
            bid = float(q["quotes"][sym]["bp"])
            if bid > 0:
                px = fill(api("POST", "/v2/orders", json={"symbol": sym, "qty": "1", "side": "sell", "type": "market", "time_in_force": "day"}))
            else:
                px = 0.0
                api("DELETE", f"/v2/positions/{sym}")  # worthless: close it out
            s["cash"] += (px or 0) * 100
            log("sell", sym, px or 0, f"expiry day; paid ${s['held']['cost']:.2f}")
        except RuntimeError as e:
            print("v6: sell problem:", e)
        s["held"] = None

    # 2) Monday-ish: buy this week's ticket (first trading day of the week)
    week = today.strftime("%G-W%V")
    if s["held"] is None and s["last_week"] != week:
        budget = max(MIN_BET, s["cash"] * BET)
        if s["cash"] < MIN_BET:
            s["last_week"] = week
            json.dump(s, open(STATE, "w"), indent=2)
            return print("v6: wallet too small for another ticket - moonshot over.")
        friday = today + timedelta(days=(4 - today.weekday()) % 7)
        cs = api("GET", "/v2/options/contracts", params={
            "underlying_symbols": UNDER, "type": "call", "expiration_date_gte": today.isoformat(),
            "expiration_date_lte": friday.isoformat(), "limit": 1000})["option_contracts"]
        cs = [c for c in cs if c["tradable"]]
        if not cs:
            return print("v6: no contracts found.")
        exp = max(c["expiration_date"] for c in cs)
        cs = sorted((c for c in cs if c["expiration_date"] == exp), key=lambda c: float(c["strike_price"]))
        syms = [c["symbol"] for c in cs]
        quotes = {}
        for i in range(0, len(syms), 100):
            quotes.update(api("GET", "/v1beta1/options/quotes/latest", base=DATA_URL,
                              params={"symbols": ",".join(syms[i:i + 100]), "feed": "indicative"})["quotes"])
        pick = next((c for c in cs if 0 < float(quotes.get(c["symbol"], {}).get("ap", 0)) * 100 <= budget), None)
        if not pick:
            s["last_week"] = week
            json.dump(s, open(STATE, "w"), indent=2)
            return print(f"v6: no ticket fits ${budget:.2f} this week.")
        ask = float(quotes[pick["symbol"]]["ap"])
        o = api("POST", "/v2/orders", json={"symbol": pick["symbol"], "qty": "1", "side": "buy", "type": "limit",
                                            "limit_price": f"{ask:.2f}", "time_in_force": "day"})
        px = fill(o)
        if px:
            s["cash"] -= px * 100
            s["held"] = {"symbol": pick["symbol"], "exp": exp, "cost": px * 100}
            spot = float(api("GET", f"/v2/stocks/{UNDER}/trades/latest", base=DATA_URL, params={"feed": "iex"})["trade"]["p"])
            log("buy", pick["symbol"], px, f"strike {pick['strike_price']} vs Tesla {spot:.2f}, expires {exp}")
        s["last_week"] = week
    json.dump(s, open(STATE, "w"), indent=2)
    print(f"v6 wallet: cash ${s['cash']:.2f}, ticket: {s['held']['symbol'] if s['held'] else 'none'}")


if __name__ == "__main__":
    main()

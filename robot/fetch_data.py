"""Step 2: download past prices from Alpaca and save them as CSV files in data/.

- Daily bars: since 2016 (for testing ideas over many years)
- 15-minute bars: last 2 years (for day-trading ideas)
Read-only: this script never places orders.
"""
import csv
import os
import sys
import time
from datetime import datetime, timedelta, timezone

import requests

DATA_URL = "https://data.alpaca.markets"
STOCKS = ["SPY", "QQQ", "AAPL", "MSFT", "NVDA", "AMZN", "TSLA", "META"]
# Extra fast movers for the Lab (15-min data only): wild stocks + 3x funds (incl. "down" funds)
LAB = ["AMD", "COIN", "MSTR", "PLTR", "SMCI", "MARA", "NFLX", "AVGO", "SHOP", "UBER",
       "TQQQ", "SQQQ", "SOXL", "SOXS", "UPRO", "TNA", "TSLL"]
CRYPTO = ["BTC/USD", "ETH/USD"]
OUT = "data"


def headers():
    key, secret = os.environ.get("ALPACA_API_KEY"), os.environ.get("ALPACA_SECRET_KEY")
    if not key or not secret:
        sys.exit("Missing keys.")
    return {"APCA-API-KEY-ID": key, "APCA-API-SECRET-KEY": secret}


def get_bars(url, params):
    """Page through Alpaca's bars endpoint and return a list of bars."""
    out, token = [], None
    while True:
        p = dict(params, limit=10000)
        if token:
            p["page_token"] = token
        r = requests.get(url, headers=headers(), params=p, timeout=60)
        if r.status_code == 429:
            time.sleep(5)
            continue
        r.raise_for_status()
        j = r.json()
        bars = j.get("bars") or {}
        if isinstance(bars, dict):  # multi-symbol shape
            bars = next(iter(bars.values()), [])
        out.extend(bars)
        token = j.get("next_page_token")
        if not token:
            return out


def save(name, bars):
    os.makedirs(OUT, exist_ok=True)
    path = os.path.join(OUT, name)
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["time", "open", "high", "low", "close", "volume"])
        for b in bars:
            w.writerow([b["t"], b["o"], b["h"], b["l"], b["c"], b["v"]])
    first = bars[0]["t"][:10] if bars else "-"
    last = bars[-1]["t"][:10] if bars else "-"
    print(f"{name:28s} {len(bars):>7,} rows  {first} -> {last}")


def stock_bars(sym, timeframe, start):
    # Free plan: full-market (SIP) history is allowed if it ends >15 min ago. Fall back to IEX.
    end = (datetime.now(timezone.utc) - timedelta(minutes=20)).isoformat()
    base = {"timeframe": timeframe, "start": start, "end": end, "adjustment": "all"}
    url = f"{DATA_URL}/v2/stocks/{sym}/bars"
    for feed in ("sip", "iex"):
        try:
            return get_bars(url, dict(base, feed=feed)), feed
        except requests.HTTPError as e:
            print(f"  {sym} {timeframe} feed={feed} failed: {e.response.status_code}")
    return [], "none"


def main():
    two_years_ago = (datetime.now(timezone.utc) - timedelta(days=730)).date().isoformat()
    for sym in STOCKS:
        bars, feed = stock_bars(sym, "1Day", "2016-01-01")
        save(f"{sym}_1day.csv", bars)
        bars, feed = stock_bars(sym, "15Min", two_years_ago)
        save(f"{sym}_15min.csv", bars)
        print(f"  (feed used: {feed})")
    for sym in LAB:
        bars, feed = stock_bars(sym, "15Min", two_years_ago)
        save(f"{sym}_15min.csv", bars)
    for sym in CRYPTO:
        name = sym.replace("/", "")
        url = f"{DATA_URL}/v1beta3/crypto/us/bars"
        save(f"{name}_1day.csv", get_bars(url, {"symbols": sym, "timeframe": "1Day", "start": "2021-01-01"}))
        save(f"{name}_15min.csv", get_bars(url, {"symbols": sym, "timeframe": "15Min", "start": two_years_ago}))


if __name__ == "__main__":
    main()

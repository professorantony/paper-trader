"""Step 1 test: connect to Alpaca PAPER trading and print the fake balance.

Safety: this robot only ever talks to Alpaca's PAPER (fake money) server.
The address is fixed in code below and cannot be changed by a setting.
"""
import os
import sys

import requests

PAPER_URL = "https://paper-api.alpaca.markets"  # fake money only. Never change this.


def main():
    key = os.environ.get("ALPACA_API_KEY")
    secret = os.environ.get("ALPACA_SECRET_KEY")
    if not key or not secret:
        sys.exit("Missing keys. Add ALPACA_API_KEY and ALPACA_SECRET_KEY as GitHub secrets.")

    headers = {"APCA-API-KEY-ID": key, "APCA-API-SECRET-KEY": secret}
    r = requests.get(f"{PAPER_URL}/v2/account", headers=headers, timeout=30)
    if r.status_code != 200:
        sys.exit(f"Alpaca said no (HTTP {r.status_code}). Check that the keys are PAPER keys and copied fully.")

    acct = r.json()
    print("Connected to Alpaca PAPER account")
    print(f"Status:        {acct.get('status')}")
    print(f"Cash:          ${float(acct.get('cash', 0)):,.2f}")
    print(f"Account value: ${float(acct.get('portfolio_value', 0)):,.2f}")
    print(f"Buying power:  ${float(acct.get('buying_power', 0)):,.2f}")

    clock = requests.get(f"{PAPER_URL}/v2/clock", headers=headers, timeout=30).json()
    print(f"US market open right now: {clock.get('is_open')}")


if __name__ == "__main__":
    main()

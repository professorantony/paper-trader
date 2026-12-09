"""Research data: daily prices for ~150 US stocks (big and mid-size) since 2016,
plus news headlines for them since 2023 (Alpaca/Benzinga news feed).
Used to test: bounce-back on many stocks, earnings-jump drift, news good/bad scoring.
Read-only. Saves to research/ (prices) and research/news/.
"""
import csv
import json
import os
import time
from datetime import datetime, timedelta, timezone

import requests

DATA_URL = "https://data.alpaca.markets"
H = {"APCA-API-KEY-ID": os.environ["ALPACA_API_KEY"], "APCA-API-SECRET-KEY": os.environ["ALPACA_SECRET_KEY"]}

UNIVERSE = """AAPL MSFT NVDA AMZN META GOOGL TSLA AVGO JPM V MA UNH XOM JNJ PG HD COST ABBV MRK PEP KO
ADBE CRM NFLX AMD INTC QCOM TXN AMAT MU LRCX ORCL CSCO IBM NOW INTU UBER SHOP PLTR SNOW CRWD
PANW DDOG ZS NET MDB TEAM OKTA TWLO DOCU ROKU ZM PINS SNAP ETSY EBAY PYPL SQ COIN HOOD SOFI
AFRM UPST RIVN LCID F GM NIO BA CAT DE GE HON LMT RTX UPS FDX DAL UAL AAL CCL RCL NCLH MAR
ABNB BKNG EXPE DIS WBD PARA CMCSA T VZ TMUS NKE LULU SBUX MCD CMG DPZ YUM WMT TGT LOW BBY
DG DLTR KR GS MS BAC WFC C SCHW AXP BLK PFE LLY BMY GILD AMGN BIIB MRNA VRTX REGN ISRG
TMO DHR CVS CI HUM ELV CVX COP OXY SLB HAL DVN MPC VLO FSLR ENPH SEDG PLUG CHPT MARA RIOT
MSTR SMCI ARM DELL HPQ WDC STX ON MRVL""".split()


def get(url, params):
    for _ in range(5):
        r = requests.get(url, headers=H, params=params, timeout=60)
        if r.status_code == 429:
            time.sleep(5)
            continue
        r.raise_for_status()
        return r.json()
    r.raise_for_status()


def prices():
    os.makedirs("research", exist_ok=True)
    end = (datetime.now(timezone.utc) - timedelta(minutes=20)).isoformat()
    for i in range(0, len(UNIVERSE), 50):
        syms = UNIVERSE[i:i + 50]
        out, token = {s: [] for s in syms}, None
        while True:
            p = {"symbols": ",".join(syms), "timeframe": "1Day", "start": "2016-01-01", "end": end,
                 "adjustment": "all", "feed": "sip", "limit": 10000}
            if token:
                p["page_token"] = token
            j = get(f"{DATA_URL}/v2/stocks/bars", p)
            for s, bars in (j.get("bars") or {}).items():
                out[s].extend(bars)
            token = j.get("next_page_token")
            if not token:
                break
        for s, bars in out.items():
            with open(f"research/{s}.csv", "w", newline="") as f:
                w = csv.writer(f)
                w.writerow(["time", "open", "high", "low", "close", "volume"])
                for b in bars:
                    w.writerow([b["t"][:10], b["o"], b["h"], b["l"], b["c"], b["v"]])
            print(f"{s:6s} {len(bars):5d} days")


def news():
    os.makedirs("research/news", exist_ok=True)
    for s in UNIVERSE:
        rows, token = [], None
        while True:
            p = {"symbols": s, "start": "2023-01-01T00:00:00Z", "limit": 50, "sort": "asc", "include_content": "false"}
            if token:
                p["page_token"] = token
            j = get(f"{DATA_URL}/v1beta1/news", p)
            for n in j.get("news", []):
                rows.append({"time": n["created_at"], "headline": n["headline"], "summary": n.get("summary", "")[:300],
                             "symbols": n.get("symbols", [])})
            token = j.get("next_page_token")
            if not token:
                break
        with open(f"research/news/{s}.jsonl", "w") as f:
            for r in rows:
                f.write(json.dumps(r) + "\n")
        print(f"news {s:6s} {len(rows):6d} headlines")


if __name__ == "__main__":
    prices()
    news()

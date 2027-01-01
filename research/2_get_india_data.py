"""
Step 2: yearly figures of the Nifty 500 companies outside finance, used to check the models on Indian companies
and to make the sector comparison. Research use only: the raw figures are not part of this repository.

  python 2_get_india_data.py          about 400 requests into data/india.json, 4 minutes

The list comes from NSE and the figures from Yahoo Finance. Read their terms before any commercial use.
"""
import csv
import json
import time
from pathlib import Path

import requests

LIST = "https://nsearchives.nseindia.com/content/indices/ind_nifty500list.csv"
URL = "https://query1.finance.yahoo.com/ws/fundamentals-timeseries/v1/finance/timeseries/{}.NS"
KEYS = {"OperatingRevenue": "rev", "OperatingIncome": "ebit", "NetIncome": "ni", "OperatingCashFlow": "cfo", "TotalAssets": "assets", "StockholdersEquity": "eq",
        "AccountsReceivable": "ar", "Inventory": "inv", "CurrentAssets": "ca", "CurrentLiabilities": "cl", "InterestExpense": "int"}
OUT = Path(__file__).parent / "data" / "india.json"


def main():
    s = requests.Session()
    s.headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/130 Safari/537.36"}
    OUT.parent.mkdir(exist_ok=True)
    out = json.loads(OUT.read_text()) if OUT.exists() else {}
    for row in csv.DictReader(s.get(LIST, timeout=30).text.splitlines()):
        sym = row["Symbol"]
        if sym in out or row["Industry"] == "Financial Services":
            continue
        r = s.get(URL.format(sym), timeout=20, params={"type": ",".join("annual" + k for k in KEYS), "period1": 1483228800, "period2": int(time.time()), "merge": "false"})
        r.raise_for_status()
        d = {"name": row["Company Name"], "sector": row["Industry"]}
        for z in r.json()["timeseries"]["result"]:
            k = z["meta"]["type"][0]
            d[KEYS[k[6:]]] = {v["asOfDate"][:4]: v["reportedValue"]["raw"] for v in z.get(k, []) if v}
        out[sym] = d
        OUT.write_text(json.dumps(out))
        time.sleep(0.2)
    print(len(out), "companies")


if __name__ == "__main__":
    main()

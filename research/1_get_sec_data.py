"""
Step 1: download yearly figures of US listed companies from the official SEC "frames" API (free, public data).

  python 1_get_sec_data.py            about 290 small files into data/sec, 5 to 10 minutes

One request at a time with a pause, as the SEC asks. Put your own contact in USER_AGENT if you run it often.
"""
import json
import time
from pathlib import Path

import requests

USER_AGENT = "FinAgent open source research"
FLOW = {"rev1": "Revenues", "rev2": "RevenueFromContractWithCustomerExcludingAssessedTax", "rev3": "SalesRevenueNet", "ni": "NetIncomeLoss", "ebit": "OperatingIncomeLoss",
        "cfo": "NetCashProvidedByUsedInOperatingActivities", "int": "InterestExpense"}
STOCK = {"assets": "Assets", "eq": "StockholdersEquity", "ar": "AccountsReceivableNetCurrent", "ca": "AssetsCurrent", "cl": "LiabilitiesCurrent"}
OUT = Path(__file__).parent / "data" / "sec"


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    s = requests.Session()
    s.headers = {"User-Agent": USER_AGENT, "Accept-Encoding": "gzip"}
    for year in range(2009, 2026):
        for key, tag in {**FLOW, **STOCK}.items():
            f = OUT / f"{key}_{year}.json"
            if f.exists():
                continue
            r = s.get(f"https://data.sec.gov/api/xbrl/frames/us-gaap/{tag}/USD/CY{year}{'Q4I' if key in STOCK else ''}.json", timeout=60)
            if r.status_code != 404:                     # 404: nobody used this tag in that year
                r.raise_for_status()
            f.write_text(json.dumps([[d["cik"], d["val"]] for d in r.json()["data"]] if r.ok else []))
            time.sleep(0.15)
        print(year, "done", flush=True)


if __name__ == "__main__":
    main()

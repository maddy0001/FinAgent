"""
fetch.py - downloads real company data into the 'input' folder.

  python fetch.py TCS                  latest annual report (PDF) + latest share price from NSE / Yahoo Finance
  python fetch.py TCS --years 2        last two annual reports (gives 3+ years of figures)
  python fetch.py --list TCS           only show what is available
  python fetch.py --us NVDA            US company: official SEC figures as a CSV you can check against

Annual reports are published once a year, so they are the latest filed, not live. Prices can be delayed.
NSE and Yahoo have no official free API: these addresses can change or block you. If that happens,
download the PDF in your browser from the page shown and put it in 'input'.
"""
import argparse
import csv
import io
import json
import re
import sys
import time
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36",
      "Accept": "*/*", "Accept-Language": "en-US,en;q=0.9"}
NSE_PAGE = "https://www.nseindia.com/companies-listing/corporate-filings-annual-reports"


class FetchError(Exception):
    pass


def nse_reports(symbol, session=None):
    """[{'from','to','url','company'}], newest first."""
    import requests
    s = session or requests.Session()
    s.headers.update(UA)
    s.headers["Referer"] = NSE_PAGE
    try:
        s.get(NSE_PAGE, timeout=20)                     # sets the cookies the next call needs
        r = s.get("https://www.nseindia.com/api/annual-reports", params={"index": "equities", "symbol": symbol}, timeout=20)
        r.raise_for_status()
        data = r.json().get("data") or []
    except (requests.RequestException, ValueError) as e:
        raise FetchError(f"NSE did not answer ({type(e).__name__})")
    out = [{"from": str(x.get("fromYr", "")), "to": str(x.get("toYr", "")), "url": x["fileName"], "company": x.get("companyName") or symbol}
           for x in data if x.get("fileName")]
    return sorted(out, key=lambda x: x["to"], reverse=True)


def price(symbol, suffix=".NS"):
    """Latest price, or None. Never raises: a missing price must not stop the report."""
    import requests
    try:
        r = requests.get(f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}{suffix}", headers=UA,
                         params={"range": "1d", "interval": "1d"}, timeout=20)
        r.raise_for_status()
        m = r.json()["chart"]["result"][0]["meta"]
        return {"price": float(m["regularMarketPrice"]), "currency": m.get("currency", ""),
                "time": time.strftime("%d %b %Y %H:%M", time.localtime(m["regularMarketTime"]))}
    except (requests.RequestException, ValueError, KeyError, IndexError, TypeError):
        return None


def save_pdf(content, dest):
    """NSE serves either a PDF or a zip that holds one."""
    if content[:2] == b"PK":
        with zipfile.ZipFile(io.BytesIO(content)) as z:
            pdfs = [i for i in z.infolist() if i.filename.lower().endswith(".pdf")]
            if not pdfs:
                raise FetchError("the downloaded zip has no PDF in it")
            content = z.read(max(pdfs, key=lambda i: i.file_size))
    if b"%PDF" not in content[:1024]:
        raise FetchError("the download is not a PDF (the site may have blocked it)")
    dest.write_bytes(content)


def get_india(symbol, years=1, list_only=False, dest=None):
    import requests
    symbol = symbol.upper().strip()
    if not re.fullmatch(r"[A-Z0-9&\-]{1,20}", symbol):
        raise FetchError("use the NSE symbol, for example TCS or M&M")
    s = requests.Session()
    reps = nse_reports(symbol, s)
    if not reps:
        raise FetchError(f"NSE lists no annual report for '{symbol}'. Check the symbol")
    print(f"{reps[0]['company']}: {len(reps)} annual report(s) on NSE")
    for x in reps[:10]:
        print(f"   FY {x['from']}-{x['to']}  {x['url']}")
    if list_only:
        return []
    px = price(symbol)
    print(f"   Share price: {px['price']:,.2f} {px['currency']} ({px['time']}, may be delayed)" if px else "   Share price: not available")
    import library
    dest = Path(dest or ROOT / "input" / library.safe(reps[0]["company"]))
    saved, seen = [], set()
    dest.mkdir(parents=True, exist_ok=True)
    for x in reps:
        if x["to"] in seen or len(saved) >= years:
            continue
        seen.add(x["to"])
        f = dest / f"{re.sub(r'[^A-Z0-9]', '_', symbol)}_FY{x['to']}.pdf"
        print(f"   Downloading {f.name} into input\\{dest.name} ...")
        r = None
        for u in dict.fromkeys((x["url"], x["url"].replace("nseindia.in/", "nseindia.com/"))):      # NSE serves both addresses
            try:
                r = s.get(u, timeout=180); r.raise_for_status()
                break
            except requests.RequestException as e:
                r, err = None, type(e).__name__
        if r is None:
            raise FetchError(f"download failed ({err})")
        save_pdf(r.content, f)
        meta = {"company": x["company"], "symbol": symbol, "source": x["url"], "downloaded": time.strftime("%d %b %Y %H:%M")}
        if px:
            meta.update(price=px["price"], price_time=px["time"])
        f.with_suffix(".json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
        saved.append(f)
    return saved


US_TAGS = {"Revenue": ["RevenueFromContractWithCustomerExcludingAssessedTax", "Revenues", "SalesRevenueNet"], "Net income": ["NetIncomeLoss"],
           "Total assets": ["Assets"], "Total equity": ["StockholdersEquity"], "Cash from operations": ["NetCashProvidedByUsedInOperatingActivities"]}


def get_us(ticker, contact):
    """Official annual figures from SEC EDGAR (free, no key). SEC asks callers to identify themselves with a contact email."""
    import requests
    if "@" not in contact:
        raise FetchError("SEC asks for a contact email: set  contact = you@example.com  under [data] in config.ini")
    h = {"User-Agent": f"FinAgent {contact}"}
    try:
        t = requests.get("https://www.sec.gov/files/company_tickers.json", headers=h, timeout=30); t.raise_for_status()
        cik = next((v["cik_str"] for v in t.json().values() if v["ticker"] == ticker.upper()), None)
        if cik is None:
            raise FetchError(f"'{ticker}' is not in the SEC ticker list")
        r = requests.get(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json", headers=h, timeout=60); r.raise_for_status()
        facts = r.json()["facts"]["us-gaap"]
    except (requests.RequestException, ValueError, KeyError) as e:
        raise FetchError(f"SEC did not answer ({type(e).__name__})")
    rows = {}
    for name, tags in US_TAGS.items():
        for tag in tags:
            for f in facts.get(tag, {}).get("units", {}).get("USD", []):
                days = 365
                if f.get("start"):
                    a, b = (time.mktime(time.strptime(f[k], "%Y-%m-%d")) for k in ("start", "end"))
                    days = (b - a) / 86400
                if f.get("form") == "10-K" and 350 <= days <= 380:
                    rows.setdefault(f["end"], {})[name] = f["val"]            # later filings overwrite earlier ones
    out = ROOT / "input" / f"{ticker.upper()}_SEC_figures.csv"
    with open(out, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh); w.writerow(["Year ended (USD)"] + list(US_TAGS))
        for end in sorted(rows, reverse=True)[:6]:
            if "Net income" in rows[end]:
                w.writerow([end] + [rows[end].get(k, "") for k in US_TAGS])
    print(f"Saved {out}")
    return [out]


def main():
    ap = argparse.ArgumentParser(description="Download real annual reports into the input folder")
    ap.add_argument("symbol", nargs="?"); ap.add_argument("--years", type=int, default=1)
    ap.add_argument("--list", action="store_true"); ap.add_argument("--us", action="store_true")
    a = ap.parse_args()
    sym = a.symbol or input("NSE symbol (for example TCS, INFY, TATASTEEL): ").strip()
    try:
        if a.us:
            import configparser
            cp = configparser.ConfigParser(); cp.read(ROOT / "config.ini", encoding="utf-8")
            files = get_us(sym, cp.get("data", "contact", fallback=""))
        else:
            files = get_india(sym, max(1, min(a.years, 5)), a.list)
    except FetchError as e:
        print(f"[!] {e}.\n    Download the PDF in your browser instead and put it in the 'input' folder:\n    {NSE_PAGE}")
        return 1
    if files and not a.us:
        (ROOT / "logs").mkdir(exist_ok=True)
        (ROOT / "logs" / "last_download.txt").write_text("\n".join(map(str, files)), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())

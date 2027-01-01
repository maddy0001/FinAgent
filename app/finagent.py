"""
FinAgent - reads a 300-500 page annual report PDF and builds a 5-year Excel model.

  python finagent.py report.pdf                    (uses config.ini)
  python finagent.py r2024.pdf r2026.pdf --mode ai (several reports -> up to 5 actual years)
  python finagent.py --pick                        (file picker window)

Agent loop:  scan pages -> try best candidate pages -> classify lines (rules, then AI)
             -> audit -> AI repair if a check fails -> re-audit -> build Excel -> AI memo
"""
import argparse
import configparser
import copy
import json
import math
import os
import sys
import time
from pathlib import Path

if getattr(sys, "frozen", False):          # running as FinAgent.exe (PyInstaller)
    HERE = Path(sys.executable).resolve().parent
    ROOT = HERE
else:
    HERE = Path(__file__).resolve().parent
    ROOT = HERE.parent
sys.path.insert(0, str(HERE))

import ai  # noqa: E402
import ca_tools  # noqa: E402
import changes  # noqa: E402
import advice  # noqa: E402
import insights  # noqa: E402
import library  # noqa: E402
import predict  # noqa: E402
import settings  # noqa: E402
import view  # noqa: E402
import redflags  # noqa: E402
from classify import CATS, audit, derive, load_user_labels, map_statement, score_audit  # noqa: E402
from extract import configure_ocr, extract_statement, scan_pdf  # noqa: E402
from model_writer import DRIVERS, dcf, project, write_model  # noqa: E402

LOG = []


def log(msg):
    line = f"[{time.strftime('%H:%M:%S')}] {msg}"
    LOG.append(line)
    try:
        print(line, flush=True)
    except UnicodeEncodeError:
        print(line.encode("ascii", "replace").decode(), flush=True)


PROGRESS = None          # the web page sets this to a function(percent, text); it may raise Cancelled


class Cancelled(Exception):
    pass


def step(pct, text):
    if PROGRESS:
        PROGRESS(pct, text)


# ------------------------------------------------------------------ statements
def page_basis(path, page):
    """consolidated / standalone / '' from the heading of a statement page."""
    import re
    import pymupdf
    from extract import page_text
    with pymupdf.open(path) as doc:
        text = page_text(doc[page], "text").lower()
    m = re.search(r"(consolidated|standalone)\s+(balance\s+sheet|statements?\s+of|cash\s*flow|profit\s+(and|&)\s+loss|income\s+statement)", text)
    return m.group(1) if m else ""


def pick_basis(path, scores, prefer):
    """One basis for all three statements: the preferred one if every statement has it, else the other."""
    found = {st: {b for b in (page_basis(path, p) for _, p in scores[st][:8]) if b} for st in scores}
    for b in (prefer, "standalone" if prefer == "consolidated" else "consolidated"):
        if all(b in found[st] for st in found):
            return b
    return ""


def statement_block(path, scores, basis, log):
    """The three statements are printed next to each other. Pick the tightest, strongest block and search only there."""
    def ok(st):
        c = scores[st][:25]
        return [x for x in c if page_basis(path, x[1]) in (basis, "")] if basis else c
    pool = {st: ok(st) for st in scores}
    if not all(pool.values()):
        return scores
    best = None
    for sb, pb in pool["BS"][:12]:
        pick = {"BS": (sb, pb)}
        for st in ("IS", "CF"):
            near = [(s - 0.25 * abs(p - pb), p) for s, p in pool[st] if abs(p - pb) <= 14]
            if near:
                pick[st] = max(near)
        total = sum(v[0] for v in pick.values()) + (3 if basis and page_basis(path, pb) == basis else 0)
        if best is None or total > best[0]:
            best = (total, pick)
    lo, hi = min(p for _, p in best[1].values()) - 3, max(p for _, p in best[1].values()) + 3
    out = {}
    for st in scores:
        near = [x for x in pool[st] if lo <= x[1] <= hi]
        first = best[1].get(st)
        near.sort(key=lambda x: (first is None or x[1] != first[1], -x[0]))
        out[st] = near or scores[st]
    log(f"  statements found together on pages {lo + 4}-{hi - 2}")
    return out


def best_statement(path, stmt, cands, aicfg, log, basis=""):
    if basis:                                  # never mix consolidated profit with a standalone balance sheet
        same = [c for c in cands if page_basis(path, c[1]) in (basis, "")]
        cands = same or cands
    tried = []
    seen = set()
    for sc, p in cands[:4]:
        for pages in ([p], [p, p + 1]):
            key = tuple(pages)
            if key in seen:
                continue
            seen.add(key)
            parsed = extract_statement(path, pages, log, stmt)
            if len(parsed["years"]) < 1 or len(parsed["items"]) < 5:
                continue
            data, src = map_statement(stmt, parsed, {"enabled": False}, log)
            dd = copy.deepcopy(data)
            der = derive(dd, parsed["years"], lambda *_: None)
            res = audit(dd, parsed["years"], stmt)
            score = score_audit(res) + 0.3 * len(data) + sc / 10 - (0.5 if len(pages) > 1 else 0)
            tried.append((score, pages, parsed, res))
    if not tried:
        log(f"  {stmt}: no usable page found")
        return None
    tried.sort(key=lambda t: -t[0])
    score, pages, parsed, res = tried[0]
    log(f"  {stmt}: picked page(s) {[q + 1 for q in pages]} (years {parsed['years']}, {len(parsed['items'])} lines, "
        f"{sum(r[2] == 'PASS' for r in res)} checks pass, {sum(r[2] == 'FAIL' for r in res)} fail) out of {len(tried)} tries")

    # AI step: only when the rules left a gap, and kept only if no arithmetic check gets worse
    data, src = map_statement(stmt, parsed, {"enabled": False}, log)
    if aicfg.get("enabled"):
        before = score_audit(res)
        d2, s2 = map_statement(stmt, parsed, aicfg, log)
        if set(d2) - set(data):
            dd = copy.deepcopy(d2); derive(dd, parsed["years"], lambda *_: None)
            if score_audit(audit(dd, parsed["years"], stmt)) >= before:
                log(f"  {stmt}: AI found {', '.join(sorted(set(d2) - set(data)))}")
                data, src = d2, s2
            else:
                log(f"  {stmt}: AI suggestion rejected by the arithmetic checks")
                for it in parsed["items"]:
                    it.pop("force", None)
                data, src = map_statement(stmt, parsed, {"enabled": False}, log)
    for it in parsed["items"]:
        it["stmt"] = stmt
    return {"data": data, "src": src, "parsed": parsed}


INDIA_UNITS = ("crores", "lakhs")
VAL_DEFAULTS = {"india": {"rf": 0.07, "beta": 1.0, "erp": 0.07, "kd": 0.09, "we": 0.80, "g": 0.05},
                "other": {"rf": 0.04, "beta": 1.2, "erp": 0.05, "kd": 0.05, "we": 0.95, "g": 0.025}}


def read_meta(pdf):
    """Company name and share price saved by fetch.py next to the PDF (if any)."""
    try:
        return json.loads(Path(pdf).with_suffix(".json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def process_pdf(path, cfg, aicfg, scanner=None):
    log(f"Reading {Path(path).name}")
    t0 = time.time()
    scores, npages, empty = scan_pdf(path, log, cfg.get("pages", ""), on_page=scanner)
    if empty > npages * 0.5:
        log("WARNING: most pages have no readable text (scanned PDF). Install Tesseract (SETUP.bat option) "
            "and set 'pages = 200-260' in config.ini to OCR only the statement pages - OCR is slow on CPU.")
    basis = pick_basis(path, scores, cfg.get("prefer", "consolidated"))
    log(f"  basis used for all statements: {basis or 'not stated in headings'}")
    scores = statement_block(path, scores, basis, log)
    out = {}
    for stmt in ("IS", "BS", "CF"):
        cands = scores[stmt]
        log(f"  {stmt}: top candidate pages {[p + 1 for _, p in cands[:4]]}")
        out[stmt] = best_statement(path, stmt, cands, aicfg, log, basis)
        if out[stmt]:
            out[stmt]["basis"] = basis
    log(f"  done in {time.time() - t0:.1f}s")
    return out


# ------------------------------------------------------------------ assumptions
def clamp(x, lo, hi):
    return max(lo, min(hi, x))


def build_assumptions(d, act, aicfg):
    y, yp = act[-1], (act[-2] if len(act) > 1 else None)
    g = lambda k, yy=y: d.get(k, {}).get(yy)
    rev = g("revenue") or 1
    growth0 = (rev / g("revenue", yp) - 1) if yp and g("revenue", yp) else 0.08
    actual_g = growth0
    growth0 = clamp(growth0, -0.10, 0.25)            # one exceptional year is not a trend
    w = [0.85, 0.65, 0.45, 0.25, 0.10]
    cogs = g("cogs") if g("cogs") is not None else rev - (g("gross_profit") if g("gross_profit") is not None else rev)
    gp = rev - cogs
    rnd, sga = g("rnd") or 0, g("sga") or 0
    ebit = g("ebit") if g("ebit") is not None else gp - rnd - sga
    oth = max(gp - rnd - sga - ebit, 0)
    bsy = max([yy for yy in act if g("total_assets", yy) is not None], default=y)
    rv_b = g("revenue", bsy) or rev
    cg_b = (g("cogs", bsy) if g("cogs", bsy) is not None else cogs) or 1
    hist = {
        "growth": [round(0.05 + (growth0 - 0.05) * wi, 4) for wi in w],
        "gm": [round(gp / rev, 4)] * 5, "rnd": [round(rnd / rev, 4)] * 5, "sga": [round(sga / rev, 4)] * 5,
        "oth": [round(oth / rev, 4)] * 5, "da": [round((g("da") or rev * 0.03) / rev, 4)] * 5,
        "capex": [round((g("capex") or rev * 0.04) / rev, 4)] * 5,
        "dso": [round((g("receivables", bsy) or 0) / rv_b * 365, 1)] * 5,
        "dio": [round((g("inventory", bsy) or 0) / cg_b * 365, 1)] * 5,
        "dpo": [round((g("payables", bsy) or 0) / cg_b * 365, 1)] * 5,
    }
    reason = (f"Worked out by rule: sales growth was {actual_g:.1%} in FY{y}" + (", which is too unusual to repeat, so the forecast starts from "
              f"{growth0:.0%}" if actual_g != growth0 else "") + f" and moves toward 5%. Margins and working-capital days stay at FY{y} levels. Change them on the Assumptions tab in Excel.")
    if aicfg.get("enabled"):
        step(84, "Asking the AI about the forecast")
        summ = f"gross margin, last actual: {hist['gm'][0]}"
        hist_g = [round(d["revenue"][a] / d["revenue"][b] - 1, 3) for a, b in zip(act[1:], act[:-1])
                  if d.get("revenue", {}).get(a) and d.get("revenue", {}).get(b)]
        summ += f"\nhistorical revenue growth by year: {hist_g}"
        log("Asking AI for base-case assumptions ...")
        s = ai.suggest_assumptions(aicfg, summ, log)
        gm0 = hist["gm"][0]                        # the AI may move growth and margin only, and only within a sane range
        bounds = {"growth": (min(growth0, 0) - 0.05, max(growth0, 0.05) + 0.10), "gm": (gm0 - 0.05, gm0 + 0.05)}
        alias = {"gross_margin": "gm"}
        used = []
        for k, v in (s or {}).items():
            k2 = alias.get(k, k)
            if k2 in bounds and isinstance(v, list) and len(v) == 5:
                try:
                    vals = [float(x) for x in v]
                except (TypeError, ValueError):
                    continue
                lo, hi = bounds[k2]
                # small models sometimes answer 12 instead of 0.12
                if max(abs(x) for x in vals) > 1.5:
                    vals = [x / 100 for x in vals]
                if all(lo <= x <= hi for x in vals):
                    hist[k2] = [round(x, 4) for x in vals]
                    used.append(k2)
        if used:
            reason = f"AI-suggested ({aicfg['model']}): {' and '.join({'growth': 'revenue growth', 'gm': 'gross margin'}[u] for u in used)}. " + str((s or {}).get("reason", ""))[:300] + \
                     " Other drivers rule-based. Always review."
            log(f"  AI assumptions accepted for {used}")
        else:
            log("  AI assumptions not usable - kept rule-based ones")
    return hist, reason


def shared_inputs(d, act, cfg):
    y = act[-1]
    g = lambda k, yy=y: d.get(k, {}).get(yy)
    pre, tax = g("pretax"), g("tax")
    t = clamp(tax / pre, 0.10, 0.35) if pre and tax is not None and pre > 0 else 0.25
    debt_now = g("debt") or 0
    prev = [yy for yy in act[:-1] if g("debt", yy) is not None]
    opening = g("debt", prev[-1]) if prev else debt_now
    ir = clamp((g("interest_expense") or 0) / opening, 0.0, 0.15) if opening else 0.06
    payout = clamp((g("dividends") or 0) / g("net_income"), 0, 1) if g("net_income") and g("net_income") > 0 else 0
    ni, eps = g("net_income"), g("eps_diluted") or g("eps_basic")
    rep = g("shares_diluted") or g("shares_basic")
    implied = ni / eps if ni and eps else None
    note = ""
    if cfg["shares_override"]:
        sh, note = float(cfg["shares_override"]), "From config.ini shares_override"
    elif rep and implied and 0.7 < rep / implied < 1.3:
        sh, note = rep, "Reported weighted diluted shares (last actual year)"
    elif implied:
        sh, note = implied, "Net income / EPS (same unit as financials). Check vs. reported share count."
    elif rep:
        sh, note = rep, "Reported shares - check unit matches financials"
    else:
        sh, note = 1.0, "NOT FOUND - enter share count (same unit as financials)"
    price = float(cfg["price"]) if cfg["price"] else None
    # other income continues at the last level; finance cost with no loans behind it (leases) is taken off here
    other = (g("other_income") or 0) + (g("interest_income") or 0) - (0 if opening else (g("interest_expense") or 0))
    return {"tax": round(t, 4), "int_rate": round(ir, 4), "payout": round(payout, 4), "other_income": round(other, 2),
            "shares": sh, "shares_note": note, "price": price}


def is_pdf(path):
    import pymupdf
    try:
        with pymupdf.open(path) as doc:
            return doc.is_pdf and not doc.needs_pass and doc.page_count > 0
    except Exception:
        return False


# ------------------------------------------------------------------ main
def run(pdfs, cfg, out_path=None, company=None):
    """Reads the PDFs and writes the Excel file and the web report. out_path=None makes a tidy name in the output folder."""
    import pymupdf
    LOG.clear()
    began = time.time()
    aicfg = dict(cfg["ai"])
    ver = settings.VERSIONS[cfg["version"]]
    log(f"FinAgent | version {ver['no']}: {ver['name']}" + (f" | AI: {aicfg['model']} on {aicfg['provider']}" if aicfg["enabled"] else " | no AI"))
    step(1, "Starting")
    n_user = load_user_labels(str(ROOT / "my_labels.csv"))
    if n_user:
        log(f"Loaded {n_user} custom label(s) from my_labels.csv")
    if cfg.get("ocr", "auto") != "off":
        if not configure_ocr(cfg["ocr"], cfg.get("tessdata", "")):
            log("OCR: Tesseract not found - scanned pages will be skipped (text PDFs are unaffected).")
        else:
            log("OCR: Tesseract found - image-only pages will be OCR'd (slow on CPU).")
    ai.STATS.clear()
    if aicfg["enabled"]:
        if cfg["version"] == "local":
            import atexit
            import local_ai
            atexit.register(local_ai.stop)               # only ends an engine that this run started
            step(2, "Waking up the AI on this PC")
            local_ok = local_ai.ready(aicfg["model"]) and local_ai.start()
        problem = "it is not set up yet: open 2_LOCAL_AI.bat and press Set up Local AI" if cfg["version"] == "local" and not local_ok else "no key has been saved" if cfg["version"] == "cloud" and not aicfg["api_key"] else ai.ping(aicfg)
        ai.STATS.append(("Connect to the AI", not problem, problem))
        if problem:
            log(f"AI is not available: {problem}. Continuing without AI, so this result is the same as the Fast version.")
            aicfg["enabled"] = False
    results = []
    scanners = {}
    for p in pdfs:
        if not is_pdf(p):
            log(f"ERROR: {Path(p).name} is not a readable PDF (damaged, password-protected or a web page saved as .pdf).")
            raise SystemExit(2)
        scanners[p] = redflags.Scanner()
        k, share = len(results), 70 / len(pdfs)
        with pymupdf.open(p) as doc:
            total = doc.page_count

        def on_page(no, text, sc=scanners[p], k=k, total=total):
            if no % 8 == 0:
                step(5 + share * (k + 0.7 * no / total), f"Reading page {no} of {total}" + (f" (report {k + 1} of {len(pdfs)})" if len(pdfs) > 1 else ""))
            sc(no, text)
        r = process_pdf(p, cfg, aicfg, on_page)
        step(5 + share * (k + 1), "Statements found. Checking the arithmetic")
        maxy = max([max(v["parsed"]["years"]) for v in r.values() if v and v["parsed"]["years"]], default=0)
        results.append((maxy, p, r))
    results.sort(key=lambda t: t[0])               # older first; newer reports override
    data, sources, items, units = {}, {}, [], []
    for _, p, r in results:
        for stmt, v in r.items():
            if not v:
                continue
            units.append(v["parsed"]["unit"])
            # one report owns a whole statement for a year: figures of two layouts are never mixed
            newer = {y for yv in v["data"].values() for y in yv}
            for k in [k for k in data if CATS.get(k, ("",))[0] == stmt]:
                for y in newer & set(data[k]):
                    del data[k][y]
            for k, yv in v["data"].items():
                data.setdefault(k, {}).update(yv)
                old = sources.get(k, []) if set(data[k]) - set(yv) else []      # keep the older report's page for the older years
                sources[k] = [f"{Path(p).name} {s}" for s in v["src"][k]] + old
            for it in v["parsed"]["items"]:
                it2 = dict(it); it2["file"] = Path(p).name
                items.append(it2)
    is_years = sorted({y for k in ("revenue", "net_income") for y in data.get(k, {})})
    if not is_years:
        log("ERROR: could not find an income statement. If the PDF is scanned (pictures of pages), see the guide, page on scanned reports.")
        raise SystemExit(2)
    act = is_years[-5:]
    india = any(u in INDIA_UNITS for u in units) or any(sc.india for sc in scanners.values())
    fin_co = any(sc.financial_co for sc in scanners.values())
    if fin_co:
        log("NOTE: this looks like a bank, NBFC or financial company. Its accounts work differently, so treat the forecast, "
            "valuation, health score and MPBF as not applicable; the extracted figures and red flags are still useful.")
    meta = read_meta(results[-1][1])
    company = company or meta.get("company") or next((n for _, p, _r in reversed(results) if (n := scanners[p].company())), "")
    if meta.get("price") and not cfg["price"]:
        cfg = dict(cfg, price=str(meta["price"]))
        log(f"Share price {meta['price']} from {meta.get('price_time', 'download')} used for comparison")
    basis = next((v["basis"] for v in results[-1][2].values() if v and v.get("basis")), "")
    derived = derive(data, act, log)
    res = audit(data, act)
    passed, failed = sum(r[2] == "PASS" for r in res), sum(r[2] == "FAIL" for r in res)
    log(f"Final extraction audit: {passed} PASS, {failed} FAIL, {sum(r[2] == 'SKIP' for r in res)} SKIP")
    for r in res:
        if r[2] == "FAIL":
            log(f"  FAIL {r[0]} {r[1]}: {r[3]}")
    if data.get("total_assets", {}).get(act[-1]) is None:
        log("WARNING: no balance sheet for the last actual year - forecast balance sheet will start from zeros.")

    # ---- full-report red-flag scan (latest report first) + insights
    flags = []
    for _, p, _r in sorted(results, key=lambda t: -t[0]):
        for fl in scanners[p].results():
            fl["file"] = Path(p).name
            if p != results[-1][1] and fl["severity"] != "HIGH":
                continue                                        # older reports: only their serious warnings still matter
            flags.append(fl)
    flags.sort(key=lambda f: redflags.SEV_ORDER[f["severity"]])
    log(f"Red-flag scan: {sum(f['severity'] == 'HIGH' for f in flags)} high, "
        f"{sum(f['severity'] == 'MEDIUM' for f in flags)} medium, {sum(f['severity'] == 'INFO' for f in flags)} info")
    step(78, "Checking warning signs on every page")
    if aicfg["enabled"]:
        flags = redflags.ai_triage(flags, aicfg, log)
    unit0 = max(set(units), key=units.count) if units else "units not stated"
    ins = insights.compute(data, act, flags, unit0)
    ins["bullets"][0:0] = ca_tools.insights(data, act, unit0)
    if fin_co:
        ins["score"] = None
        ins["cap_note"] = "Not scored: looks like a bank, NBFC or financial company, where these ratios mislead."
        ins["bullets"].insert(0, "This looks like a bank, NBFC or financial company. Do not use the forecast, valuation, distress scores or MPBF: they are built for trading, manufacturing and service companies.")
    log(f"Insights: health score {ins['score']}/100; " + "; ".join(f"{a}={l}" for a, l, *_ in ins["lights"]))

    assump, reason = build_assumptions(data, act, aicfg)
    sh = shared_inputs(data, act, cfg)
    v = {**VAL_DEFAULTS["india" if india else "other"], **cfg["val"]}
    wacc = v["we"] * (v["rf"] + v["beta"] * v["erp"]) + (1 - v["we"]) * v["kd"] * (1 - sh["tax"])
    y = act[-1]
    g = lambda k: data.get(k, {}).get(y) or 0
    base0 = {k: g(k) for k in ("revenue", "receivables", "inventory", "payables", "ppe", "debt", "equity", "cash")}
    base0["cogs"] = g("cogs") or base0["revenue"] - g("gross_profit")
    bridge = g("cash") + g("securities") - g("debt")
    snapshot = {}
    dmap = {k: (bd, brd) for k, _l, _f, bd, brd in DRIVERS}
    for nm, j in (("Base", None), ("Bull", 0), ("Bear", 1)):
        a = {k: [x + (dmap[k][j] if j is not None else 0) for x in assump[k]] for k in dmap}
        rows = project(base0, a, sh)
        ev, vps, tvp = dcf(rows, {"wacc": wacc, "g": v["g"]}, bridge, sh["shares"])
        snapshot[nm] = {"rev": rows[-1]["rev"], "ebitm": rows[-1]["ebit"] / rows[-1]["rev"] if rows[-1]["rev"] else 0,
                        "fcf": rows[-1]["fcf"], "vps": vps, "ev": ev, "tvp": tvp, "rows": rows}
    # what growth does today's share price assume?
    implied = None
    if cfg["price"] and sh["shares"] and not fin_co and base0["revenue"]:
        base_a = {k: list(assump[k]) for k in dmap}

        def value_at(extra):
            rows_ = project(base0, dict(base_a, growth=[x + extra for x in base_a["growth"]]), sh)
            return dcf(rows_, {"wacc": wacc, "g": v["g"]}, bridge, sh["shares"])[1]
        extra = predict.market_view(float(cfg["price"]), value_at)
        yearly = lambda e: (math.prod(1 + x + e for x in base_a["growth"]) ** (1 / len(base_a["growth"])) - 1)
        implied = {"price": float(cfg["price"]), "base": yearly(0), "needed": None if extra is None else yearly(extra), "value": snapshot["Base"]["vps"]}
    step(84, "Comparing with past companies")
    newest = results[-1][1]
    pred = predict.build(data, act[-1], india, fin_co, meta.get("symbol", ""), company or "")
    new_words = []
    if len(results) > 1 and results[-1][0] - results[-2][0] == 1:
        new_words = changes.compare(scanners[newest].pages, scanners[results[-2][1]].pages)
        log(f"Wording compared with last year's report: {len(new_words)} new point(s) worth reading")
    unit = max(set(units), key=units.count) if units else "units not stated"
    b = snapshot["Base"]
    log(f"Base case: FY{y + 5}E revenue {b['rev']:,.0f}, value/share {b['vps']:,.2f} (WACC {wacc:.2%}, g {v['g']:.2%})")
    memo = None
    if aicfg["enabled"]:
        step(88, "Writing the summary")
        facts = "\n".join("- " + x for x in [f"{company or 'The company'}, FY{y}, amounts in {unit}"] + [f"{a}: {m} ({ {'G': 'good', 'A': 'watch', 'R': 'concern'}[l]})" for a, l, m, _w in ins["lights"] if not a.startswith("Governance")]
                          + [x for x in ins["bullets"] if "flag" not in x and "warning" not in x][:6])
        log("Asking AI to write the memo ...")
        memo = ai.memo(aicfg, facts, log)
        if memo:                                                # this sentence is counted, not written by the AI
            memo += " The page-by-page scan found " + " and ".join(f"{sum(f['severity'] == s for f in flags)} {n}" for s, n in (("HIGH", "high"), ("MEDIUM", "medium"))) + " warning signs to check."
    ctx = {"data": data, "unit": unit, "actual_years": act, "sources": sources, "derived": set(derived),
           "assump": assump, "assump_reason": reason, "shared": sh, "val": v, "audit": res, "items": items,
           "log": LOG, "company": company or name_from_file(pdfs[-1]), "files": ", ".join(Path(p).name for p in pdfs),
           "version": cfg["version"], "ai_steps": list(ai.STATS), "ai_model": aicfg["model"], "ai_provider": aicfg["provider"],
           "wacc": wacc, "newest": Path(results[-1][1]).name, "big_ratio_changes": ca_tools.big_changes(data, act) if india else [], "base0": base0,
           "pdfs": [str(p) for p in pdfs], "symbol": meta.get("symbol", ""), "snapshot": snapshot, "memo": memo,
           "insights": ins, "pred": pred, "implied": implied, "changes": new_words, "two_years": len(results) > 1, "newest_pages": scanners[newest].pages_seen, "flags": flags, "india": india, "financial_co": fin_co, "basis": basis,
           "price_note": f"{meta['price_time']}, may be delayed" if meta.get("price_time") else "", "pages_scanned": sum(scanners[p].pages_seen for p in pdfs)}
    ctx["advice"] = advice.build(data, act, ctx)
    step(92, "Building the Excel file")
    folder = None
    if not out_path:
        short = meta.get("symbol") or ctx["company"]
        folder = library.new_run_folder(ctx["company"], y, cfg["version"])
        out_path = folder / f"{safe_name(short)}_FY{y}_{ver['name'].replace(' ', '_')}.xlsx"
        ctx["pdfs"] = [str(library.file_pdf(p, ctx["company"])) for p in pdfs]          # loose PDFs go into the company's folder
    ctx["ai_line"] = view.ai_line(ctx)
    log(ctx["ai_line"])
    write_model(str(out_path), ctx)
    step(97, "Drawing the charts")
    html = Path(out_path).with_suffix(".html")
    ctx["seconds"] = round(time.time() - began)
    page = view.write_html(html, ctx, Path(out_path).name)
    if folder:
        info = library.details_from_page(page, time.time())
        info.update(page=html.name, excel=Path(out_path).name, seconds=ctx["seconds"], started_from=cfg.get("started_from", "Command Prompt"), tool=settings.APP_VERSION,
                    pdfs=[{"name": Path(p).name, "mb": round(Path(p).stat().st_size / 1e6, 1), "pages": scanners[q].pages_seen} for p, q in zip(ctx["pdfs"], pdfs)])
        library.write_details(folder, info)
        library.write_list()
    log(f"Saved: {out_path}")
    log(f"Saved: {html}")
    step(100, "Done")
    return str(out_path), res, snapshot


def name_from_file(path):
    """INFY_FY2026.pdf -> INFY, used only when the report's company name is not known."""
    import re
    stem = Path(path).stem
    return re.sub(r"(?:[_\-\s]+(?:FY)?|(?<=[A-Za-z]))[_\-\s]*(?:20)?\d\d(?:[_\-\s]*(?:20)?\d\d)?$", "", stem, flags=re.I).replace("_", " ").strip() or stem


def safe_name(text):
    import re
    return re.sub(r"[^A-Za-z0-9&-]+", "_", re.sub(r"\b(limited|ltd|inc|corporation)\b\.?", "", str(text), flags=re.I)).strip("_")[:50] or "Report"


def pick_files():
    """Windows file window (through PowerShell, so the private Python needs no extra parts)."""
    if os.name != "nt":
        return []
    import subprocess
    folder = str(ROOT / "input").replace("'", "''")
    ps = ("[Console]::OutputEncoding=[Text.Encoding]::UTF8; Add-Type -AssemblyName System.Windows.Forms; "
          "$d=New-Object System.Windows.Forms.OpenFileDialog; $d.Multiselect=$true; $d.Filter='PDF|*.pdf'; "
          f"$d.Title='Choose annual report PDF(s)'; $d.InitialDirectory='{folder}'; "
          "if($d.ShowDialog() -eq 'OK'){$d.FileNames}")
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-STA", "-Command", ps], capture_output=True, encoding="utf-8", timeout=900)
        return [x.strip() for x in r.stdout.splitlines() if x.strip()]
    except (OSError, subprocess.TimeoutExpired):
        return []


def main():
    ap = argparse.ArgumentParser(description="PDF annual report -> 5-year Excel financial model")
    ap.add_argument("pdfs", nargs="*")
    ap.add_argument("--version", choices=list(settings.VERSIONS), help="fast (no AI), local (AI on this PC) or cloud (online AI)")
    ap.add_argument("--config", default=str(ROOT / "config.ini"))
    ap.add_argument("--out")
    ap.add_argument("--company")
    ap.add_argument("--pick", action="store_true", help="open a file picker")
    ap.add_argument("--pages", help="only scan these pages, e.g. 180-260 (faster, needed for scanned PDFs)")
    a = ap.parse_args()
    cfg = settings.load(a.config, a.version)
    if a.pages:
        cfg["pages"] = a.pages
    pdfs = a.pdfs
    if a.pick or not pdfs:
        pdfs = pick_files()
        if not pdfs:
            print("Name the PDF to read, for example: app\\finagent.py INFY_FY2026.pdf")
            raise SystemExit(1)
    if not pdfs:
        print("No PDF given. Put PDFs in the 'input' folder or drag them onto START.bat.")
        raise SystemExit(1)
    for i, p in enumerate(pdfs):
        if not os.path.exists(p):
            there = library.find_pdf(p)                      # input\\INFY_FY2026.pdf still works after the PDF moved to input\\INFY
            if there:
                pdfs[i] = str(there)
                continue
            print(f"File not found: {p}")
            raise SystemExit(1)
    (Path(a.out).parent if a.out else ROOT / "output").mkdir(parents=True, exist_ok=True)
    logf = ROOT / "logs" / "last_run.log"
    logf.parent.mkdir(exist_ok=True)
    try:
        run(pdfs, cfg, a.out, a.company)
    except Exception:
        import traceback
        LOG.append(traceback.format_exc())
        raise
    finally:                                   # keep the log when a run fails: that is when it is needed
        logf.write_text("\n".join(LOG), encoding="utf-8")


if __name__ == "__main__":
    main()

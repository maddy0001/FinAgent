"""
view.py - packs one result into the web report (report.html): a single file that opens offline in any browser.

collect(ctx) also feeds the Dashboard tab in Excel, so both always show the same figures.
"""
import json
import os
import re
import time
from pathlib import Path

import ca_tools
import settings
from advice import one_unit

HERE = Path(__file__).resolve().parent
LABELS = {
    "revenue": "Revenue from operations", "other_income": "Other income", "cogs": "Cost of goods sold / services", "gross_profit": "Gross profit",
    "employee": "Employee cost", "ebit": "Operating profit (EBIT)", "interest_expense": "Finance costs", "exceptional": "One-off (exceptional) items", "pretax": "Profit before tax", "tax": "Tax expense",
    "net_income": "Profit after tax", "eps_diluted": "Diluted earnings per share", "cash": "Cash and cash equivalents", "securities": "Current investments and other bank balances",
    "receivables": "Trade receivables", "inventory": "Inventories", "total_current_assets": "Total current assets", "ppe": "Property, plant and equipment",
    "intangibles": "Goodwill and intangibles", "total_assets": "Total assets", "payables": "Trade payables", "st_debt": "Short-term borrowings", "debt": "Total borrowings",
    "total_current_liabilities": "Total current liabilities", "total_liabilities": "Total liabilities", "equity": "Net worth (total equity)", "cfo": "Cash from operations",
    "da": "Depreciation and amortisation", "capex": "Capital expenditure", "dividends": "Dividends paid", "buybacks": "Share buybacks", "debt_repaid": "Loans repaid"}
REVIEW = {"revenue": "Price, volume or new customers? Test cut-off around year-end.", "cogs": "Does it move with revenue? Check input prices and stock valuation.",
          "employee": "Headcount or pay? Check bonus and gratuity provisions.", "interest_expense": "Recompute on average borrowings.", "da": "Recompute; check additions and useful lives.",
          "tax": "Prepare a rate reconciliation; check deferred tax.", "receivables": "Get the ageing; test receipts after year-end.", "inventory": "Attend the count; test slow-moving stock.",
          "payables": "Look for unrecorded liabilities; check dues to micro and small suppliers.", "debt": "Agree to bank confirmations and charge records.",
          "ppe": "Vouch additions; check capitalisation and title deeds.", "cash": "Get direct bank confirmations.", "securities": "Confirm holdings; check valuation.",
          "intangibles": "Test for impairment.", "equity": "Reconcile the statement of changes in equity.", "cfo": "Why does cash differ from profit?"}


def ai_line(ctx):
    """One sentence that says exactly what the AI did in this run."""
    v = ctx["version"]
    if v == "fast":
        return "Version 1, Fast: no AI was used."
    name = f"Version {settings.VERSIONS[v]['no']}, {settings.VERSIONS[v]['name']}"
    steps = ctx["ai_steps"]
    if steps and not steps[0][1]:
        return f"{name}: the AI could not be used ({steps[0][2]}). This result is the same as the Fast version."
    work = steps[1:]
    ok, bad = [s for s in work if s[1]], [s for s in work if not s[1]]
    where = f"{ctx['ai_model']} on {ctx['ai_provider']}"
    if not ok:
        return f"{name}: connected to {where}, but no AI step finished" + (f" ({bad[0][2]})." if bad else ".")
    if bad:
        return f"{name}: AI used for {len(ok)} of {len(work)} steps ({where}). Skipped: " + "; ".join(f"{n.lower()} ({why})" for n, _o, why in bad) + "."
    return f"{name}: AI used for all {len(ok)} steps ({where})."


def _pages(src):
    """'report.pdf p.288 'Revenue'' -> {file, page, label}"""
    out = []
    for s in src or []:
        m = re.match(r"(.+?\.pdf) p\.(\d+) '(.*)'$", s, re.I | re.S)
        out.append({"file": m.group(1), "page": int(m.group(2)), "label": m.group(3)} if m else {"file": "", "page": None, "label": s})
    return out


def collect(ctx, out=settings.ROOT / "output" / "report.html"):
    d, act, ins = ctx["data"], ctx["actual_years"], ctx["insights"]
    t, p = act[-1], act[-2] if len(act) > 1 and act[-2] == act[-1] - 1 else None
    g = lambda k, y=t: d.get(k, {}).get(y)
    z = lambda k, y=t: g(k, y) or 0
    fy = [t + i for i in range(1, 6)]
    figs = []
    for k, lab in LABELS.items():
        if any(g(k, y) is not None for y in act):
            figs.append({"key": k, "label": lab, "v": [g(k, y) for y in act], "src": _pages(ctx["sources"].get(k)),
                         "calc": [f"{k} {y}" in ctx["derived"] for y in act]})
    sch3 = []
    if ctx["india"]:
        for name, u, n, dn, nn, dnn, nt in ca_tools.ratio_inputs(d, act):
            a = n[0] / dn[0] if None not in (n[0], dn[0]) and dn[0] else None
            b = n[1] / dn[1] if None not in (n[1], dn[1]) and dn[1] else None
            ch = (a - b) / abs(b) if None not in (a, b) and b else None
            sch3.append({"name": name, "unit": u, "cy": a, "py": b, "ch": ch, "num": nn, "den": dnn, "note": nt,
                         "draft": ca_tools._reason(n, dn, nn, dnn) if ch is not None and abs(ch) > 0.25 else ""})
    bank = {}
    ca, cl = g("total_current_assets"), g("total_current_liabilities")
    if ctx["india"] and not ctx["financial_co"] and ca is not None and cl is not None:
        bb = z("st_debt")
        ocl, gap = cl - bb, ca - (cl - bb)
        nwc, margin = ca - cl, 0.25 * ca
        tnw = z("equity") - z("intangibles")
        bank = {"ca": ca, "ocl": ocl, "gap": gap, "margin": margin, "nwc": nwc, "mpbf": max(0, gap - max(margin, nwc)), "bb": bb, "nayak": 0.2 * z("revenue"),
                "current": ca / cl if cl else None, "toltnw": z("total_liabilities") / tnw if tnw > 0 else None,
                "cover": z("ebit") / z("interest_expense") if z("interest_expense") else None}
    fo = ins["forensic"]
    alt = fo["altman"].get(max(fo["altman"])) if fo["altman"] else None
    inp = settings.ROOT / "input"
    files = []
    for f in ctx["pdfs"]:
        f = Path(f).resolve()
        ours = f.is_relative_to(inp.resolve()) and f.drive == Path(out).resolve().drive
        files.append({"name": f.name, "id": f.relative_to(inp.resolve()).as_posix() if ours else "", "href": Path(os.path.relpath(f, Path(out).resolve().parent)).as_posix() if ours else ""})
    snap = {k: {"vps": s["vps"], "rows": [{x: r[x] for x in ("rev", "ebit", "ni", "fcf", "da", "cash")} for r in s["rows"]]} for k, s in ctx["snapshot"].items()}
    L = {k: z(k) for k in ("revenue", "ebit", "interest_expense", "other_income", "interest_income", "debt", "receivables", "inventory", "payables", "cogs", "net_income", "pretax", "tax", "da")}
    say = {"Revenue - COGS = Gross profit": "Sales less cost = gross profit", "Pretax - Tax = Net income": "Profit before tax less tax = profit after tax", "Gross profit - Opex = EBIT": "Gross profit less expenses = operating profit",
           "CFO + CFI + CFF = change in cash": "Three cash flows add up to the change in cash", "Cash-flow net income = IS net income": "Profit is the same in the cash flow and the profit and loss"}
    audit = [{"check": say.get(a, a), "year": y, "status": s, "detail": x.replace(".00", "")} for a, y, s, x in ctx["audit"]]
    D = {
        "company": ctx["company"], "symbol": ctx["symbol"], "unit": one_unit(ctx["unit"]), "india": ctx["india"], "cur": "\u20b9" if ctx["india"] else "", "fin_co": ctx["financial_co"],
        "basis": ctx["basis"], "version": ctx["version"], "version_no": settings.VERSIONS[ctx["version"]]["no"], "version_name": settings.VERSIONS[ctx["version"]]["name"],
        "ai_line": ai_line(ctx), "ai_steps": [{"step": a, "ok": b, "note": c} for a, b, c in ctx["ai_steps"]], "ai_model": ctx["ai_model"], "memo": ctx["memo"] or "",
        "made": time.strftime("%d %b %Y, %H:%M"), "seconds": ctx.get("seconds"), "tool": settings.APP_VERSION, "files": files, "newest": ctx["newest"], "pages": ctx["pages_scanned"], "act": act, "fy": fy, "has_prev": bool(p),
        "figs": figs, "last": L, "score": ins["score"], "cap_note": ins["cap_note"],
        "lights": [{"area": a, "light": l, "text": m, "why": w} for a, l, m, w in ins["lights"]], "bullets": ins["bullets"],
        "flags": [{k: f.get(k, "") for k in ("area", "severity", "meaning", "pages", "snippet", "ai", "ca_ref", "ca_step", "file", "count")} for f in ctx["flags"]],
        "altman": {"z": alt["z"], "zone": alt["zone"]} if alt else None,
        "piotroski": {"score": fo["piotroski"]["score"], "of": fo["piotroski"]["of"], "tests": fo["piotroski"]["tests"]} if fo["piotroski"] else None,
        "beneish": {"m": fo["beneish"]["m"], "flag": fo["beneish"]["flag"]} if fo["beneish"] else None,
        "advice": ctx["advice"], "sch3": sch3, "bank": bank, "review": REVIEW, "audit": audit,
        "forecast": snap, "assump": ctx["assump"], "assump_reason": ctx["assump_reason"], "shared": ctx["shared"], "wacc": ctx["wacc"], "val": ctx["val"], "val_g": ctx["val"]["g"],
        "price_note": ctx["price_note"], "pred": ctx.get("pred"), "implied": ctx.get("implied"), "changes": ctx.get("changes") or [], "two_years": ctx.get("two_years", False), "newest_pages": ctx.get("newest_pages"), "log": list(ctx["log"]),
    }
    import explain                                           # here, because it reads the finished page data
    D["explain"] = explain.build(D)
    return D


def write_html(path, ctx, xlsx_name):
    data = collect(ctx, path)
    data["xlsx"] = xlsx_name
    Path(path).write_text(render(data), encoding="utf-8")
    return data


def render(data):
    """The whole page as text, from the data of one result."""
    # "<" is escaped so that text from a PDF can never become part of the page's code
    blob = json.dumps(data, ensure_ascii=False, default=str).replace("<", "\\u003c").replace("\u2028", " ").replace("\u2029", " ")
    css = (HERE / "web" / "style.css").read_text(encoding="utf-8")
    js = "\n".join((HERE / "web" / n).read_text(encoding="utf-8") for n in ("charts.js", "charts2.js", "report.js"))
    page = (HERE / "web" / "report.html").read_text(encoding="utf-8")
    title = re.sub(r"[<>&]", " ", f"{data['company']} FY{data['act'][-1]} - FinAgent {data['version_name']}")
    return page.replace("{{TITLE}}", title).replace("/*CSS*/", css).replace("/*JS*/", js).replace("{{DATA}}", blob)

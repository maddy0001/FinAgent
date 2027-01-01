"""
selftest.py - builds realistic dummy annual reports and checks the agent reads them correctly.

  python selftest.py          -> US 10-K style (NVIDIA FY2026 case numbers, 400 pages)
  python selftest.py --india  -> also an Ind AS style report (standalone + consolidated, Rs crore)
"""
import random
import sys
import time
from pathlib import Path

import pymupdf

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))

LOREM = ("The Company continued to invest in its platform, supply chain and people during the year. "
         "Management believes that demand trends, pricing and product mix will remain the key drivers. "
         "Risk factors include competition, export controls, customer concentration and supply constraints. ")


def _fmt(v, dec=0, paren=True):
    if v is None:
        return "—"
    s = f"{abs(v):,.{dec}f}"
    return f"({s})" if v < 0 and paren else s


def statement_page(doc, heading, unit, years, rows, note_col=False, dollar=True):
    page = doc.new_page(width=612, height=792)
    y = 60
    page.insert_text((150, y), heading, fontsize=12, fontname="hebo"); y += 16
    page.insert_text((200, y), f"({unit})", fontsize=9); y += 24
    xs = [400, 470, 540][-len(years):] if len(years) <= 3 else [330, 400, 470, 540]
    if note_col:
        page.insert_text((330, y), "Note", fontsize=8, fontname="hebo")
    for x, yr in zip(xs, years):
        page.insert_text((x - 30, y), yr, fontsize=8, fontname="hebo")
    y += 18
    for r in rows:
        if r is None:
            y += 6
            continue
        label, vals = r[0], r[1]
        dec = r[2] if len(r) > 2 else 0
        page.insert_text((50 if vals else 40, y), label, fontsize=8, fontname="hebo" if not vals else "helv")
        if vals:
            if note_col and len(r) > 3:
                page.insert_text((335, y), str(r[3]), fontsize=8)
            for i, (x, v) in enumerate(zip(xs, vals)):
                txt = _fmt(v, dec)
                if dollar and i == 0 and label.lower().startswith(("revenue", "total", "cash and", "net income")):
                    page.insert_text((x - 62, y), "$", fontsize=8)
                w = pymupdf.get_text_length(txt, fontsize=8)
                page.insert_text((x - w, y), txt, fontsize=8)
        y += 12
    page.insert_text((50, 760), "See accompanying notes to the consolidated financial statements.", fontsize=7)


def filler(doc, n, rnd, title="Annual Report"):
    for _ in range(n):
        p = doc.new_page(width=612, height=792)
        p.insert_text((50, 50), title, fontsize=9)
        y = 80
        for _ in range(28):
            p.insert_text((50, y), (LOREM[rnd.randint(0, 80):] + f" In fiscal {rnd.randint(2019, 2026)}, "
                                   f"amounts were {rnd.randint(10, 9999):,} million.")[:110], fontsize=8)
            y += 22


def text_page(doc, title, paras):
    p = doc.new_page(width=612, height=792)
    p.insert_text((50, 50), title, fontsize=11, fontname="hebo")
    y = 80
    for para in paras:
        words, line = para.split(), ""
        for w in words:
            if len(line) + len(w) > 105:
                p.insert_text((50, y), line, fontsize=8); y += 11; line = ""
            line += w + " "
        p.insert_text((50, y), line, fontsize=8); y += 20


def make_us(path):
    rnd = random.Random(7)
    doc = pymupdf.open()
    p = doc.new_page(); p.insert_text((150, 300), "NVIDIA CORPORATION  FORM 10-K  (TEST COPY)", fontsize=16)
    p = doc.new_page(); p.insert_text((50, 60), "TABLE OF CONTENTS", fontsize=12)
    for i, t in enumerate(["Consolidated Statements of Income 51", "Consolidated Balance Sheets 53",
                           "Consolidated Statements of Cash Flows 55", "Notes to the Consolidated Financial Statements 57"]):
        p.insert_text((50, 100 + 20 * i), t, fontsize=10)
    filler(doc, 45, rnd)
    # decoy: MD&A summary table (only 2 years, partial)
    statement_page(doc, "Item 7. Management's Discussion - Summary of results", "In millions", ["FY2026", "FY2025"],
                   [("Revenue", [215938, 130497]), ("Gross margin", [71.1, 75.0], 1), ("Operating expenses", [23076, 16405]),
                    ("Operating income", [130387, 81453]), ("Net income", [120067, 72880])], dollar=False)
    # decoy: quarterly table
    statement_page(doc, "Selected quarterly data - three months ended", "In millions",
                   ["Q4 2026", "Q3 2026", "Q2 2026", "Q1 2026"],
                   [("Revenue", [68127, 57006, 46743, 44062]), ("Net income", [42960, 31910, 26422, 18775])])
    filler(doc, 178, rnd)
    text_page(doc, "Report of Independent Registered Public Accounting Firm", [
        "Opinion on the Financial Statements. In our opinion, the consolidated financial statements present fairly, in all material respects, the financial position of the Company.",
        "Critical Audit Matters. The critical audit matters communicated below are matters arising from the current period audit. Valuation of inventories - excess and obsolete.",
        "Internal control over financial reporting. Management did not identify any material weakness in internal control over financial reporting as of January 25, 2026."])
    text_page(doc, "Customers", ["Direct Customer A accounted for 16% of total revenue for fiscal year 2026, attributable primarily to the Compute & Networking segment."])
    yrs3 = ["Jan 25, 2026", "Jan 26, 2025", "Jan 28, 2024"]
    statement_page(doc, "NVIDIA Corporation and Subsidiaries  Consolidated Statements of Income",
                   "In millions, except per share data", yrs3, [
        ("Revenue", [215938, 130497, 60922]), ("Cost of revenue", [62475, 32639, 16621]),
        ("Gross profit", [153463, 97858, 44301]), ("Operating expenses", []),
        ("Research and development", [18497, 12914, 8675]), ("Sales, general and administrative", [4579, 3491, 2654]),
        ("Total operating expenses", [23076, 16405, 11329]), ("Operating income", [130387, 81453, 32972]),
        ("Interest income", [2300, 1786, 866]), ("Interest expense", [-260, -247, -257]),
        ("Other, net", [9023, 1034, 237]), ("Total other income (expense)", [11063, 2573, 846]),
        ("Income before income tax", [141450, 84026, 33818]), ("Income tax expense", [21383, 11146, 4058]),
        ("Net income", [120067, 72880, 29760]), None, ("Net income per share:", []),
        ("Basic", [4.92, 2.97, 1.21], 2), ("Diluted", [4.90, 2.94, 1.19], 2), None,
        ("Weighted average shares used in per share computation:", []),
        ("Basic", [24390, 24555, 24690]), ("Diluted", [24514, 24804, 24940])])
    statement_page(doc, "NVIDIA Corporation and Subsidiaries  Consolidated Statements of Comprehensive Income", "In millions", yrs3,
                   [("Net income", [120067, 72880, 29760]), ("Other comprehensive income, net of tax", [120, -50, 30]),
                    ("Total comprehensive income", [120187, 72830, 29790])])
    yrs2 = ["Jan 25, 2026", "Jan 26, 2025"]
    statement_page(doc, "NVIDIA Corporation and Subsidiaries  Consolidated Balance Sheets", "In millions, except par value", yrs2, [
        ("Assets", []), ("Current assets:", []),
        ("Cash and cash equivalents", [10605, 8589]), ("Marketable securities", [51951, 34621]),
        ("Accounts receivable, net", [38466, 23065]), ("Inventories", [21403, 10080]),
        ("Prepaid expenses and other current assets", [3500, 3771]), ("Total current assets", [125925, 80126]),
        ("Property and equipment, net", [10383, 6283]), ("Goodwill", [6000, 5188]), ("Intangible assets, net", [1000, 807]),
        ("Other assets", [63495, 19197]), ("Total assets", [206803, 111601]), None,
        ("Liabilities and Shareholders' Equity", []), ("Current liabilities:", []),
        ("Accounts payable", [9812, 6310]), ("Accrued and other current liabilities", [20000, 11737]),
        ("Short-term debt", [999, 0]), ("Total current liabilities", [30811, 18047]),
        ("Long-term debt", [7469, 8463]), ("Other long-term liabilities", [11230, 5764]),
        ("Total liabilities", [49510, 32274]), None,
        ("Shareholders' equity:", []), ("Common stock and additional paid-in capital", [11500, 11261]),
        ("Retained earnings", [145793, 68066]), ("Total shareholders' equity", [157293, 79327]),
        ("Total liabilities and shareholders' equity", [206803, 111601])])
    statement_page(doc, "NVIDIA Corporation and Subsidiaries  Consolidated Statements of Cash Flows", "In millions", yrs3, [
        ("Cash flows from operating activities:", []), ("Net income", [120067, 72880, 29760]),
        ("Adjustments to reconcile net income to net cash provided by operating activities:", []),
        ("Stock-based compensation expense", [6800, 4737, 3549]), ("Depreciation and amortization", [2843, 1864, 1508]),
        ("Changes in operating assets and liabilities, net", [-26992, -15392, -6727]),
        ("Net cash provided by operating activities", [102718, 64089, 28090]),
        ("Cash flows from investing activities:", []),
        ("Purchases of marketable securities", [-45958, -17185, -9509]),
        ("Purchases related to property and equipment and intangible assets", [-6042, -3236, -1069]),
        ("Net cash used in investing activities", [-52000, -20421, -10566]),
        ("Cash flows from financing activities:", []),
        ("Payments related to repurchases of common stock", [-47702, -33706, -9533]),
        ("Dividends paid", [-1000, -834, -395]), ("Other financing", [0, -7819, -3705]),
        ("Net cash used in financing activities", [-48702, -42359, -13633]),
        ("Change in cash and cash equivalents", [2016, 1309, 3891])])
    filler(doc, 400 - doc.page_count, rnd, "Notes to the Consolidated Financial Statements")
    doc.save(path)
    return {"revenue": {2026: 215938, 2025: 130497, 2024: 60922}, "ebit": {2026: 130387}, "net_income": {2026: 120067},
            "total_assets": {2026: 206803, 2025: 111601}, "equity": {2026: 157293}, "cfo": {2026: 102718},
            "da": {2026: 2843}, "capex": {2026: 6042}, "debt": {2026: 8468, 2025: 8463}, "receivables": {2026: 38466},
            "inventory": {2026: 21403}, "payables": {2026: 9812}, "cash": {2026: 10605}, "securities": {2026: 51951},
            "shares_diluted": {2026: 24514}, "ppe": {2026: 10383}}


def make_india(path):
    """Ind AS layout: Note column, Rs crore, no gross profit / EBIT line, standalone BEFORE consolidated."""
    rnd = random.Random(3)
    doc = pymupdf.open()
    p = doc.new_page(); p.insert_text((150, 300), "SAMPLE INDUSTRIES LIMITED  ANNUAL REPORT 2024-25 (TEST)", fontsize=14)
    filler(doc, 56, rnd, "Board's Report")
    text_page(doc, "Independent Auditor's Report", [
        "Qualified Opinion. We have audited the consolidated financial statements. In our opinion, except for the effects of the matter described in the Basis for Qualified Opinion section, the statements give a true and fair view.",
        "Basis for Qualified Opinion. The Company has given loans to related parties aggregating Rs 1,450 crores which are overdue; we are unable to obtain sufficient evidence regarding their recoverability.",
        "Emphasis of Matter. We draw attention to Note 42 regarding a show cause notice received from SEBI.",
        "Report on CARO 2020: no fraud by the Company or on the Company has been noticed or reported during the year."])
    text_page(doc, "Shareholding of Promoters", [
        "As on March 31, 2025, 38% of the promoter shareholding was pledged with lenders as security for loans taken by group companies.",
        "Contingent liabilities: claims against the company not acknowledged as debts Rs 820 crores (previous year Rs 610 crores)."])
    for kind, k in (("Standalone", 0.6), ("Consolidated", 1.0)):
        yrs = ["Year ended March 31, 2025", "Year ended March 31, 2024"]
        R = lambda a, b: [round(a * k, 2), round(b * k, 2)]
        statement_page(doc, f"{kind} Statement of Profit and Loss for the year ended March 31, 2025", "Rs in crores", yrs, [
            ("Income", []), ("Revenue from operations", R(48000, 42000), 2, 24), ("Other income", R(900, 700), 2, 25),
            ("Total income", R(48900, 42700), 2), ("Expenses", []),
            ("Cost of materials consumed", R(26000, 23500), 2, 26), ("Purchases of stock-in-trade", R(3000, 2600), 2),
            ("Changes in inventories of finished goods and work-in-progress", R(-400, -300), 2, 27),
            ("Employee benefits expense", R(3600, 3200), 2, 28), ("Finance costs", R(650, 700), 2, 29),
            ("Depreciation and amortisation expense", R(1800, 1650), 2, 30), ("Other expenses", R(6900, 6050), 2, 31),
            ("Total expenses", R(41550, 37400), 2), ("Profit before tax", R(7350, 5300), 2),
            ("Tax expense", []), ("Current tax", R(1700, 1250), 2), ("Deferred tax", R(150, 80), 2),
            ("Total tax expense", R(1850, 1330), 2), ("Profit for the year", R(5500, 3970), 2), None,
            ("Earnings per equity share (face value Rs 10 each)", []), ("Basic", [round(27.50 * k, 2), round(19.85 * k, 2)], 2, 35),
            ("Diluted", [round(27.40 * k, 2), round(19.80 * k, 2)], 2)], note_col=True, dollar=False)
        yb = ["As at March 31, 2025", "As at March 31, 2024"]
        statement_page(doc, f"{kind} Balance Sheet as at March 31, 2025", "Rs in crores", yb, [
            ("ASSETS", []), ("Non-current assets", []), ("Property, plant and equipment", R(16000, 15000), 2, 3),
            ("Capital work-in-progress", R(1200, 900), 2, 3), ("Financial assets - investments", R(2500, 2100), 2, 5),
            ("Other non-current assets", R(1300, 1200), 2), ("Total non-current assets", R(21000, 19200), 2),
            ("Current assets", []), ("Inventories", R(7000, 6400), 2, 8), ("Current investments", R(3000, 2000), 2, 9),
            ("Trade receivables", R(6500, 5900), 2, 10), ("Cash and cash equivalents", R(1500, 1100), 2, 11),
            ("Bank balances other than cash and cash equivalents", R(500, 400), 2, 12),
            ("Other current assets", R(1500, 1400), 2), ("Total current assets", R(20000, 17200), 2),
            ("Total assets", R(41000, 36400), 2), None, ("EQUITY AND LIABILITIES", []),
            ("Equity share capital", R(2000, 2000), 2, 15), ("Other equity", R(21500, 17500), 2, 16),
            ("Total equity", R(23500, 19500), 2), ("Non-current liabilities", []),
            ("Borrowings", R(5000, 5800), 2, 17), ("Other non-current liabilities", R(1500, 1400), 2),
            ("Current liabilities", []), ("Borrowings", R(2000, 2200), 2, 18),
            ("Trade payables", R(6000, 5100), 2, 19), ("Other current liabilities", R(3000, 2400), 2),
            ("Total liabilities", R(17500, 16900), 2), ("Total equity and liabilities", R(41000, 36400), 2)],
            note_col=True, dollar=False)
        statement_page(doc, f"{kind} Statement of Cash Flows for the year ended March 31, 2025", "Rs in crores", yrs, [
            ("A. Cash flow from operating activities", []), ("Profit before tax", R(7350, 5300), 2),
            ("Depreciation and amortisation expense", R(1800, 1650), 2), ("Finance costs", R(650, 700), 2),
            ("Working capital changes", R(-1300, -900), 2), ("Income taxes paid", R(-1800, -1300), 2),
            ("Net cash generated from operating activities", R(6700, 5450), 2),
            ("B. Cash flow from investing activities", []), ("Purchase of property, plant and equipment", R(-3200, -2800), 2),
            ("Purchase of investments", R(-1400, -600), 2),
            ("Net cash used in investing activities", R(-4600, -3400), 2),
            ("C. Cash flow from financing activities", []), ("Repayment of borrowings", R(-1000, -500), 2),
            ("Dividends paid", R(-1100, -900), 2), ("Finance costs paid", R(-600, -650), 2),
            ("Net cash used in financing activities", R(-1700, -2050), 2),
            ("Net increase in cash and cash equivalents", R(400, 0), 2)], dollar=False)
        filler(doc, 40, rnd, f"Notes to {kind} Financial Statements")
    filler(doc, 320 - doc.page_count, rnd, "Corporate Governance Report")
    doc.save(path)
    return {"revenue": {2025: 48000, 2024: 42000}, "net_income": {2025: 5500}, "total_assets": {2025: 41000},
            "equity": {2025: 23500}, "debt": {2025: 7000}, "cfo": {2025: 6700}, "capex": {2025: 3200},
            "da": {2025: 1800}, "cogs": {2025: 28600}, "interest_expense": {2025: 650}, "cash": {2025: 1500},
            "securities": {2025: 3500}, "receivables": {2025: 6500}, "payables": {2025: 6000}}


def make_sme(path):
    """Small company in Schedule III Division I (AS) format: Rs in lakhs, roman numerals, bare TOTAL rows, no current subtotals."""
    rnd = random.Random(5)
    doc = pymupdf.open()
    filler(doc, 20, rnd, "Directors' Report")
    text_page(doc, "Independent Auditor's Report", [
        "Companies Act, 2013. In our opinion the financial statements give a true and fair view. There is a risk that a material weakness exists.",
        "CARO 2020: no whistle-blower complaints received by the Company during the year. The Company has not defaulted in repayment of loans."])
    ye = ["As at 31.03.2025", "As at 31.03.2024"]
    statement_page(doc, "BALANCE SHEET AS AT 31ST MARCH 2025", "Rs. in Lakhs", ye, [
        ("I. EQUITY AND LIABILITIES", []), ("(1) Shareholders' Funds", []),
        ("(a) Share Capital", [500, 500], 2, 2), ("(b) Reserves and Surplus", [1240.50, 980.25], 2, 3),
        ("(2) Non-Current Liabilities", []), ("(a) Long-term borrowings", [610.00, 720.00], 2, 4),
        ("(b) Deferred tax liabilities (Net)", [45.50, 41.75], 2, 5),
        ("(3) Current Liabilities", []), ("(a) Short-term borrowings", [890.00, 640.00], 2, 6), ("(b) Trade payables", []),
        ("total outstanding dues of micro enterprises and small enterprises", [120.00, 60.00], 2, 7),
        ("total outstanding dues of creditors other than micro enterprises", [410.00, 455.00], 2, 7),
        ("(c) Other current liabilities", [130.00, 98.00], 2, 8), ("(d) Short-term provisions", [54.00, 45.00], 2, 9),
        ("TOTAL", [4000.00, 3540.00], 2), ("II. ASSETS", []), ("(1) Non-current assets", []),
        ("(a) Property, Plant and Equipment", [1450.00, 1390.00], 2, 10), ("(b) Long-term loans and advances", [90.00, 85.00], 2, 11),
        ("(2) Current assets", []), ("(a) Inventories", [980.00, 760.00], 2, 12), ("(b) Trade receivables", [1210.00, 890.00], 2, 13),
        ("(c) Cash and bank balances", [95.00, 260.00], 2, 14), ("(d) Short-term loans and advances", [175.00, 155.00], 2, 15),
        ("TOTAL", [4000.00, 3540.00], 2)], note_col=True, dollar=False)
    statement_page(doc, "STATEMENT OF PROFIT AND LOSS FOR THE YEAR ENDED 31ST MARCH 2025", "Rs. in Lakhs", ["2024-25", "2023-24"], [
        ("I. Revenue from operations", [6200.00, 5600.00], 2, 16), ("II. Other income", [24.00, 18.00], 2, 17),
        ("III. Total Income (I+II)", [6224.00, 5618.00], 2), ("IV. Expenses:", []),
        ("Cost of materials consumed", [4350.00, 3880.00], 2, 18), ("Changes in inventories of finished goods", [-110.00, -40.00], 2, 19),
        ("Employee benefits expense", [610.00, 540.00], 2, 20), ("Finance costs", [148.00, 132.00], 2, 21),
        ("Depreciation and amortization expense", [142.00, 136.00], 2, 10), ("Other expenses", [734.00, 648.00], 2, 22),
        ("Total expenses", [5874.00, 5296.00], 2),
        ("V. Profit before exceptional and extraordinary items and tax (III-IV)", [350.00, 322.00], 2),
        ("VI. Exceptional items", [None, 12.00], 2, 23), ("VII. Profit/(Loss) before tax (V-VI)", [350.00, 310.00], 2),
        ("VIII. Tax expense:", []), ("(1) Current tax", [86.00, 76.00], 2), ("(2) Deferred tax", [3.75, 2.00], 2),
        ("Total tax expense", [89.75, 78.00], 2), ("IX. Profit/(Loss) for the period (VII-VIII)", [260.25, 232.00], 2),
        ("Basic and Diluted (Rs.)", [5.21, 4.64], 2, 24)], note_col=True, dollar=False)
    statement_page(doc, "CASH FLOW STATEMENT FOR THE YEAR ENDED 31ST MARCH 2025", "Rs. in Lakhs", ["2024-25", "2023-24"], [
        ("A. Cash flow from operating activities", []), ("Profit before tax", [350, 310], 2), ("Depreciation", [142, 136], 2),
        ("Net cash generated from/(used in) operating activities", [44, 330], 2),
        ("B. Cash flow from investing activities", []), ("Purchase of property, plant and equipment", [-202, -150], 2),
        ("Net cash used in investing activities", [-201, -148], 2), ("C. Cash flow from financing activities", []),
        ("Repayment of long-term borrowings", [-110, -90], 2), ("Interest paid", [-148, -132], 2),
        ("Net cash used in financing activities", [-8, -102], 2), ("Net increase/(decrease) in cash and cash equivalents", [-165, 80], 2)], dollar=False)
    filler(doc, 25, rnd, "Notes to Financial Statements")
    doc.save(path)
    return {"revenue": {2025: 6200, 2024: 5600}, "pretax": {2025: 350, 2024: 310}, "net_income": {2025: 260.25}, "cogs": {2025: 4240},
            "total_assets": {2025: 4000, 2024: 3540}, "equity": {2025: 1740.5, 2024: 1480.25}, "debt": {2025: 1500, 2024: 1360},
            "st_debt": {2025: 890}, "payables": {2025: 530, 2024: 515}, "cash": {2025: 95}, "receivables": {2025: 1210},
            "total_current_assets": {2025: 2460, 2024: 2065}, "total_current_liabilities": {2025: 1604, 2024: 1298}, "cfo": {2025: 44}, "capex": {2025: 202}}


def text_repair_tests():
    """Font and heading problems met in real annual reports."""
    from classify import _norm, rule_classify
    from extract import clean_text, detect_unit, years_in
    t = [(clean_text("Pro\ufb01t before tax"), "Profit before tax"), (clean_text("ENQMPZFF CFOF\u0107UT FYQFOTF"), "Employee benefits expense"),
         (years_in("2024-25 2023-24"), ["2025", "2024"]), (years_in("31-Mar-25 31-Mar-24"), ["2025", "2024"]),
         (detect_unit("(Amount in INR crores, unless otherwise stated)"), "crores"), (detect_unit("(\u20b9 in Lakhs)"), "lakhs"),
         (_norm("IX. Profit/(Loss) for the period (VII-VIII)"), "profit for the period"),
         (rule_classify("IS", {"label": "Diluted earnings per share", "values": {2025: 15.7}}), "eps_diluted")]
    bad = 0
    for got, want in t:
        if got != want:
            bad += 1
            print(f"   TEXT REPAIR: expected {want!r}, got {got!r}")
    print(f"   text repair checks: {len(t) - bad}/{len(t)} passed")
    return bad


def app_tests():
    """The safety rules around the AI, the question finder and the web app. No internet needed."""
    import threading
    import requests
    import ai
    import settings
    import web
    res = []

    class R:                                              # a provider that says "too many requests"
        def __init__(self, header, text): self.headers, self.text = header, text
    res.append(("wait time from header", ai.retry_after(R({"retry-after": "7"}, "")) == 7.0))
    res.append(("wait time from message", abs(ai.retry_after(R({}, "Please try again in 1m2.5s")) - 62.5) < 1e-9))
    real = ai.chat
    ai.chat = lambda *a, **k: "Sales grew 9.6% in the year. Profit was 999 crore. The audit found nothing. Cash was strong."
    try:
        ai.STATS.append(("Written summary", True, ""))
        res.append(("AI sentence with an unknown number is removed", ai.memo({}, "Sales grew 9.6%", lambda *_: None) == "Sales grew 9.6% in the year. Cash was strong."))
    finally:
        ai.chat = real
        ai.STATS.clear()
    res.append(("AI sentence with the wrong direction is removed", ai._wrong_way("Margin is 20.9%, up from 21.1%.") and not ai._wrong_way("Margin is 20.9%, down from 21.1%.")))
    res.append(("the three versions load", all(settings.load(version=v)["ai"]["enabled"] == (v != "fast") for v in settings.VERSIONS)))
    res += library_tests() + download_tests()
    srv = web.Server(("127.0.0.1", 0), web.H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        s = requests.Session(); s.trust_env = False
        u = f"http://127.0.0.1:{srv.server_port}"
        res.append(("page opens", "Choose a version" in s.get(u + "/").text))
        res.append(("another site is refused", s.get(u + "/", headers={"Host": "example.com"}).status_code == 403 and all(s.post(u + "/api/state", json={}).status_code == 403 for _ in range(50))))
        res.append(("only PDFs are accepted", "not a PDF" in s.post(u + "/api/upload?name=x.pdf", data=b"hello", headers={"X-FinAgent": web.TOKEN}).text))
        res.append(("files outside the folder stay closed", s.get(u + "/pdf/..%5C..%5Cconfig.ini").status_code == 404))
    finally:
        srv.shutdown()
    for name, ok in res:
        if not ok:
            print(f"   APP CHECK FAILED: {name}")
    print(f"   app checks: {sum(ok for _n, ok in res)}/{len(res)} passed")
    return sum(not ok for _n, ok in res)


def library_tests():
    """Runs are kept apart, can be labelled, deleted and put back, and nothing outside the folders can be touched."""
    import json
    import tempfile
    import library as lib
    keep, res = (lib.INPUT, lib.OUTPUT), []
    with tempfile.TemporaryDirectory() as t:
        lib.INPUT, lib.OUTPUT = Path(t) / "input", Path(t) / "output"
        try:
            lib.INPUT.mkdir(); lib.OUTPUT.mkdir()
            (Path(t) / "secret.pdf").write_bytes(b"x"); (lib.INPUT / "a.pdf").write_bytes(b"%PDF")
            pdf = lib.file_pdf(lib.INPUT / "a.pdf", "Test & Co. Limited")
            res.append(("a PDF goes into its company folder", lib.rel(pdf, lib.INPUT) == "Test & Co/a.pdf" and lib.find_pdf("a.pdf").resolve() == pdf.resolve()))
            one, two = (lib.new_run_folder("Test & Co. Limited", 2026, "fast", 1.7e9) for _ in range(2))
            for d in (one, two):
                lib.write_details(d, {"company": "Test & Co. Limited", "fy": 2026, "version": "fast", "version_name": "Fast", "when": "2027-01-01 10:31", "status": "New", "note": "", "page": "r.html", "excel": "r.xlsx", "pdfs": [{"name": "a.pdf"}]})
            i = lib.rel(one, lib.OUTPUT)
            lib.update(i, "Reviewed", "=1+1")
            r = next(x for x in lib.runs() if x["id"] == i)
            res.append(("two runs in one minute are both kept, and a label is saved", two.name == one.name + " (2)" and len(lib.runs()) == 2 and (r["status"], r["note"]) == ("Reviewed", "=1+1") and "'=1+1" in (lib.OUTPUT / "All reports.csv").read_text(encoding="utf-8-sig")))
            lib.move("report", i, True); gone = len(lib.runs()), len(lib.runs(trash=True))
            lib.move("report", lib.runs(trash=True)[0]["id"], False)
            res.append(("a deleted run can be put back", gone == (1, 1) and len(lib.runs()) == 2))
            bad = [lib.move("pdf", "../secret.pdf", True), lib.move("report", "Test & Co", True), lib.move("report", "..", True), lib.update("../input", "New")]
            res.append(("only real runs and PDFs can be deleted", all("error" in b for b in bad) and (Path(t) / "secret.pdf").exists() and len(lib.runs()) == 2))
            lib.move("report", i, True); lib.empty()
            res.append(("emptying erases only deleted items", len(lib.runs()) == 1 and not lib.runs(trash=True) and pdf.exists()))
        finally:
            lib.INPUT, lib.OUTPUT = keep
    return res


def download_tests():
    """The NSE download, with a pretend NSE, so that it needs no internet."""
    import json
    import tempfile
    from unittest import mock
    import requests
    import fetch

    class Answer:
        content = b"%PDF-1.4 test"
        def raise_for_status(self): pass
        def json(self): return {"data": [{"fromYr": str(y - 1), "toYr": str(y), "fileName": f"https://nsearchives.nseindia.com/{y}.pdf", "companyName": "Test Limited"} for y in (2024, 2025, 2026)]}
    res = []
    with tempfile.TemporaryDirectory() as t, mock.patch.object(requests.Session, "get", lambda self, *a, **k: Answer()), mock.patch.object(fetch, "price", lambda s: {"price": 10.0, "currency": "INR", "time": "today"}):
        try:
            files = fetch.get_india("M&M", 2, dest=t)
            res.append(("two annual reports are downloaded from NSE", [f.name for f in files] == ["M_M_FY2026.pdf", "M_M_FY2025.pdf"] and json.loads(files[0].with_suffix(".json").read_text(encoding="utf-8"))["price"] == 10.0))
        except Exception as e:
            print("   download test stopped:", repr(e)); res.append(("two annual reports are downloaded from NSE", False))
        try:
            fetch.get_india("../x", 1, dest=t); ok = False
        except fetch.FetchError:
            ok = True
        res.append(("a wrong NSE symbol is refused", ok))
    return res


def page_ok(out):
    """The web report holds its data, and no text from the PDF can break out of it."""
    import json
    import re
    t = Path(out).with_suffix(".html").read_text(encoding="utf-8")
    m = re.search(r'id="data">(.*?)</script>', t, re.S)
    if not m or "<" in m.group(1) or not json.loads(m.group(1))["figs"]:
        return False
    # every chart must say how it is calculated
    js, known = (Path(__file__).parent / "web" / "report.js").read_text(encoding="utf-8"), (Path(__file__).parent / "explain.py").read_text(encoding="utf-8")
    ids = set(re.findall(r'class="chart" id="(\w+)"', js)) | set(re.findall(r",'([a-z]\d)'(?:,`|\))", js)) | set(re.findall(r'data-x="(\w+)"', js))
    lost = sorted(i for i in ids if f'add("{i}"' not in known)
    if lost or len(ids) < 30:
        print("   charts without an explanation:", lost)
    return not lost and len(ids) >= 30


def check(expected, data, label):
    bad = 0
    for k, yv in expected.items():
        for y, v in yv.items():
            got = data.get(k, {}).get(y)
            ok = got is not None and abs(got - v) <= max(0.6, abs(v) * 0.0005)
            bad += not ok
            if not ok:
                print(f"   MISMATCH {label} {k} {y}: expected {v}, got {got}")
    return bad


def prediction_tests():
    """The models must load, rank a weak company as riskier than a strong one, and give ranges in order."""
    import changes
    import predict
    def company(growth, margin, cash, debt):
        rev = {2024: 1000.0, 2025: 1000.0 * (1 + growth)}
        d = {"revenue": rev, "ebit": {2024: 1000 * margin, 2025: rev[2025] * margin}, "net_income": {2024: 700 * margin, 2025: rev[2025] * margin * .7}, "total_assets": {2024: 900.0, 2025: 950.0}, "cfo": {2024: cash, 2025: cash},
             "total_liabilities": {2024: debt, 2025: debt}, "equity": {2024: 900 - debt, 2025: 950 - debt}, "total_current_assets": {2024: 400.0, 2025: 420.0}, "total_current_liabilities": {2024: 220.0, 2025: 240.0}, "interest_expense": {2024: 20.0, 2025: 20.0}}
        return predict.build(d, 2025, True, False, "", "Test company")
    strong, weak, bad = company(.15, .18, 160.0, 250.0), company(-.12, .005, -60.0, 800.0), 0
    try:
        bad += strong["range"]["sales"][0] != sorted(strong["range"]["sales"][0]) or strong["range"]["profit"] != sorted(strong["range"]["profit"])
        for a, b in zip(strong["risks"], weak["risks"]):
            bad += a["key"] == b["key"] and not a["p"] < b["p"]
        bad += not strong["peers"] or predict.build({"revenue": {2025: 1.0}}, 2025, True, True, "", "Test bank")["why_not"] == ""
        root = predict.market_view(150.0, lambda x: 100 + 1000 * x)
        bad += abs(root - .05) > .001
        base = [(i, f"Independent auditor report. The company measures inventory item{'abcdefghij'[i % 10] * 3} at cost or net realisable value as described in accounting note{'klmnopqrst'[i // 10] * 3} of these statements.") for i in range(60)]
        new = changes.compare(base + [(99, "Notes to the financial statements. The holding company received a show-cause notice from the customs authority alleging wrong classification of imported copper cathodes during the year.")], base)
        bad += [x["pages"] for x in new] != [[99]]
    except (KeyError, TypeError, IndexError) as e:
        print("   prediction test stopped:", repr(e)); bad += 1
    print(f"Predictions and wording tests: {'PASS' if not bad else 'FAIL'}")
    return int(bad)


def main():
    import finagent
    tdir = ROOT / "logs" / "selftest"
    tdir.mkdir(parents=True, exist_ok=True)
    cfg = finagent.settings.load(ROOT / "config.ini")
    if "--fast" in sys.argv:
        cfg = finagent.settings.load(ROOT / "config.ini", "fast")
    total_bad = text_repair_tests() + prediction_tests() + app_tests()
    tests = [("us_10k_test.pdf", make_us, "NVIDIA test")]
    if "--india" in sys.argv:
        tests.append(("india_indas_test.pdf", make_india, "Sample Industries test"))
        tests.append(("sme_as_test.pdf", make_sme, "Sample SME test"))
    for fname, maker, company in tests:
        pdf = tdir / fname
        exp = maker(str(pdf))
        print(f"\n=== SELF-TEST: {fname} ({pymupdf.open(str(pdf)).page_count} pages) ===")
        t0 = time.time()
        if fname.startswith("india"):
            cfg["price"] = ""
        out, res, snap = finagent.run([str(pdf)], cfg, str(tdir / (Path(fname).stem + "_model.xlsx")), company)
        import openpyxl
        wb = openpyxl.load_workbook(out)
        assert {"Summary", "Assumptions", "Actuals", "Model", "Valuation", "Checks"} <= set(wb.sheetnames)
        from classify import CATS  # noqa
        # re-read extracted numbers from the run
        data = finagent_last_data(out)
        bad = check(exp, data, fname)
        wb2 = openpyxl.load_workbook(out)
        if not page_ok(out) or not {"Dashboard", "Company_Ideas", "CA_Checklist", "Predictions", "How_Calculated"} <= set(wb2.sheetnames):
            print("   web report or Dashboard is incomplete"); bad += 1
        assert {"Insights", "Ratios", "Forensic", "Red_Flags"} <= set(wb2.sheetnames)
        rf = wb2["Red_Flags"]
        found = {(rf.cell(r, 1).value, rf.cell(r, 3).value.split("  [")[0]) for r in range(5, rf.max_row + 1) if rf.cell(r, 3).value}
        highs = {m for s_, m in found if s_ == "HIGH"}
        if fname != "us_10k_test.pdf" and not {"SchIII_Ratios", "CMA_Data", "Audit_Planning"} <= set(wb2.sheetnames):
            print("   CA sheets missing"); bad += 1
        if not fname.startswith("india"):
            if highs:
                print("   FALSE red flags on clean report:", highs); bad += 1
        else:
            need = {"Auditor could not fully sign off on the accounts", "Money lent to group / promoter entities, recovery in doubt",
                    "Promoter shares pledged - forced selling risk"}
            if not need <= highs:
                print("   MISSED red flags:", need - highs); bad += 1
            if any("Fraud" in m for m in highs):
                print("   'no fraud' was wrongly flagged"); bad += 1
        print(f"   red flags HIGH: {sorted(highs)}")
        fails = [r for r in res if r[2] == "FAIL"]
        print(f"   extraction mismatches: {bad} | audit FAILs: {len(fails)} | time {time.time() - t0:.1f}s")
        total_bad += bad + len(fails)
    print("\nSELF-TEST RESULT:", "PASS" if total_bad == 0 else f"FAIL ({total_bad} issues) - see above")
    return 0 if total_bad == 0 else 1


def finagent_last_data(xlsx):
    """Read back the Actuals tab (values) to compare with the known answers."""
    import openpyxl
    ws = openpyxl.load_workbook(xlsx)["Actuals"]
    years = []
    c = 2
    while ws.cell(4, c).value and str(ws.cell(4, c).value).startswith("FY"):
        years.append(int(str(ws.cell(4, c).value)[2:6])); c += 1
    keymap = {"Revenue": "revenue", "Cost of revenue": "cogs", "Operating income (EBIT)": "ebit", "Net income": "net_income",
              "Total assets": "total_assets", "Total equity": "equity", "Cash from operations": "cfo", "D&A": "da",
              "Capex": "capex", "Total debt": "debt", "Receivables": "receivables", "Inventory": "inventory",
              "Payables": "payables", "Cash & equivalents": "cash", "Marketable securities / investments": "securities",
              "Diluted shares": "shares_diluted", "Net PP&E": "ppe", "Interest expense": "interest_expense", "Income before tax": "pretax", "Total current assets": "total_current_assets",
              "Total current liabilities": "total_current_liabilities", "  of which short-term borrowings": "st_debt"}
    from ca_tools import INDIA
    keymap.update({INDIA[k]: v for k, v in list(keymap.items()) if k in INDIA})
    out = {}
    for r in range(5, ws.max_row + 1):
        k = keymap.get(ws.cell(r, 1).value)
        if k:
            out[k] = {y: ws.cell(r, 2 + i).value for i, y in enumerate(years) if ws.cell(r, 2 + i).value is not None}
    return out


if __name__ == "__main__":
    sys.exit(main())

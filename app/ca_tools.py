"""
ca_tools.py - working papers a Chartered Accountant can use straight away.

  SchIII_Ratios    the ratios Schedule III asks companies to disclose, with the >25% change test
  CMA_Data         draft Forms II-VI (operating statement, balance sheet, holding levels, MPBF, fund flow)
  Audit_Planning   materiality worksheet (SA 320) and year-on-year analytical review (SA 520)

Everything is a live formula. Blue cells are inputs you can overwrite.
These are drafts for professional review, not a certificate or an audit conclusion.
"""
from openpyxl.formatting.rule import CellIsRule, FormulaRule
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter as L

F, NAVY = "Arial", "1F3864"
HEAD, SUB = PatternFill("solid", fgColor=NAVY), PatternFill("solid", fgColor="D9E1F2")
YEL, RED = PatternFill("solid", fgColor="FFFF00"), PatternFill("solid", bgColor="FFC7CE", fgColor="FFC7CE")
NUM, PCT, X = '#,##0.00;(#,##0.00);"-"', '0.0%;(0.0%);"-"', "0.00"

# id in redflags.RULES -> where a CA follows it up (Indian standards; CARO = CARO 2020 clause)
CA_REFS = {
    "qualified": ("SA 705", "Read the basis paragraph; quantify the effect on profit and net worth"),
    "adverse": ("SA 705", "Do not rely on the figures until the matter is resolved"),
    "going_concern": ("SA 570; CARO (xix)", "Check net worth, cash losses, debt due in 12 months and support letters"),
    "emphasis": ("SA 706", "Trace to the note referred to and assess the exposure"),
    "kam": ("SA 701", "Use the key audit matters to choose focus areas"),
    "material_weakness": ("Sec 143(3)(i)", "Find the control that failed and the balances it touches"),
    "ifc": ("Sec 143(3)(i)", "Find the control that failed and the balances it touches"),
    "auditor_change": ("CARO (xviii); Form ADT-3", "Read the outgoing auditor's reasons; communicate before accepting the audit"),
    "fraud": ("SA 240; CARO (xi); Sec 143(12)", "Check amount, period and whether it was reported under section 143(12)"),
    "restatement": ("Ind AS 8 / AS 5", "Compare restated and original figures; use restated ones for trends"),
    "policy_change": ("Ind AS 8 / AS 5", "Remove the effect before comparing years"),
    "rpt_loans": ("CARO (iii), (iv); Sec 185, 186", "Check approvals, interest, repayment schedule and overdue amounts"),
    "rpt": ("Ind AS 24 / AS 18; Sec 188; CARO (xiii)", "Agree balances to confirmations; check arm's-length support"),
    "pledge": ("SEBI SAST Regulations", "Check the latest pledge disclosure on the stock exchange"),
    "default": ("CARO (ix)", "Match lender, amount and days of delay to bank confirmations"),
    "contingent": ("Ind AS 37 / AS 29", "Compare with net worth; read the legal opinion on large items"),
    "regulator": ("SA 250", "Get the notice, the reply and the current status"),
    "tax_demand": ("CARO (vii)(b)", "Agree disputed dues, forum and amount paid under protest"),
    "concentration": ("Ind AS 108", "Test the customer's receivable ageing and the contract end date"),
    "impairment": ("Ind AS 36 / AS 28", "Review the assumptions behind recoverable amount"),
}


def _p(ws, ref, v, fmt=None, bold=False, color="000000", fill=None, wrap=False):
    c = ws[ref]; c.value = v; c.font = Font(name=F, size=10, bold=bold, color=color)
    if fmt: c.number_format = fmt
    if fill: c.fill = fill
    if wrap: c.alignment = Alignment(wrap_text=True, vertical="top")
    return c


def _title(ws, t, sub):
    ws["A1"].value = t; ws["A1"].font = Font(name=F, bold=True, size=14, color=NAVY)
    ws["A2"].value = sub; ws["A2"].font = Font(name=F, size=9, italic=True, color="595959")
    ws.sheet_view.showGridLines = False
    ws.sheet_properties.tabColor = "7030A0"


def _head(ws, r, labels):
    for i, h in enumerate(labels):
        _p(ws, f"{L(1 + i)}{r}", h, bold=True, color="FFFFFF", fill=HEAD, wrap=True)


# ================================================================ Schedule III
def ratio_inputs(d, act):
    """[(name, formula text, (num_cy, den_cy), (num_py, den_py), num_name, den_name, unit, note)]"""
    if len(act) < 2 or act[-2] != act[-1] - 1:
        return []
    t, p = act[-1], act[-2]
    g = lambda k, y: d.get(k, {}).get(y)
    z = lambda k, y: g(k, y) or 0
    # averages need the opening balance of BOTH years; otherwise use closing balances for both (same basis)
    pp = p - 1
    has_open = all(g(k, pp) is not None for k in ("equity", "receivables"))
    def bal(k, y):
        v = g(k, y)
        if v is None:
            return None
        return (v + z(k, y - 1)) / 2 if has_open else v
    word = "Average" if has_open else "Closing"
    basis = "" if has_open else "Closing balances used for both years: the opening balance of the earlier year is not in this report. Add last year's report to use averages."
    cost = lambda y: g("cogs", y)
    buys = lambda y: g("purchases", y) if g("purchases", y) is not None else g("cogs", y)
    debt = lambda y: z("debt", y) + z("lease_liab", y)
    wc = lambda y: None if g("total_current_assets", y) is None or g("total_current_liabilities", y) is None else \
        g("total_current_assets", y) - g("total_current_liabilities", y)
    ebit = lambda y: None if g("pretax", y) is None else g("pretax", y) + z("interest_expense", y)
    ce = lambda y: None if g("equity", y) is None else g("equity", y) - z("intangibles", y) + z("debt", y) + z("dtl", y)
    ds = lambda y: z("interest_expense", y) + z("debt_repaid", y)
    eads = lambda y: None if g("net_income", y) is None else g("net_income", y) + z("da", y) + z("interest_expense", y)
    no_rep = "" if "debt_repaid" in d else "Loan principal repaid was not found: add it to the denominator."
    pair = lambda fn: (fn(t), fn(p))
    R = [
        ("Current ratio", "times", pair(lambda y: g("total_current_assets", y)), pair(lambda y: g("total_current_liabilities", y)), "Current assets", "Current liabilities", ""),
        ("Debt-equity ratio", "times", pair(debt), pair(lambda y: g("equity", y)), "Borrowings + lease liabilities", "Shareholders' equity", ""),
        ("Debt service coverage ratio", "times", pair(eads), pair(ds), "PAT + depreciation + finance costs", "Finance costs + principal repaid", no_rep),
        ("Return on equity", "%", pair(lambda y: g("net_income", y)), pair(lambda y: bal("equity", y)), "Profit after tax", f"{word} equity", basis),
        ("Inventory turnover ratio", "times", pair(cost), pair(lambda y: bal("inventory", y)), "Cost of goods sold", f"{word} inventory", basis),
        ("Trade receivables turnover ratio", "times", pair(lambda y: g("revenue", y)), pair(lambda y: bal("receivables", y)), "Revenue from operations", f"{word} trade receivables", basis),
        ("Trade payables turnover ratio", "times", pair(buys), pair(lambda y: bal("payables", y)), "Purchases (or cost of goods sold)", f"{word} trade payables", basis),
        ("Net capital turnover ratio", "times", pair(lambda y: g("revenue", y)), pair(wc), "Revenue from operations", "Working capital", ""),
        ("Net profit ratio", "%", pair(lambda y: g("net_income", y)), pair(lambda y: g("revenue", y)), "Profit after tax", "Revenue from operations", ""),
        ("Return on capital employed", "%", pair(ebit), pair(ce), "Profit before tax + finance costs", "Tangible net worth + debt + deferred tax liability", ""),
        ("Return on investment", "%", (None, None), (None, None), "Income from investments", "Average investments", "Not computed: enter income from investments and average investments from the notes."),
    ]
    return R


def _chg(a, b):
    return a / b - 1 if a is not None and b not in (None, 0) and b > 0 else None


def big_changes(d, act):
    out = []
    for name, _u, n, dn, nn, dnn, _note in ratio_inputs(d, act):
        if None in n or None in dn or 0 in dn or n[1] == 0:
            continue
        ch = (n[0] / dn[0]) / (n[1] / dn[1]) - 1
        if abs(ch) > 0.25:
            out.append((name, ch))
    return out


def _reason(n, dn, nn, dnn):
    say = lambda nm, c: f"{nm} {'rose' if c >= 0 else 'fell'} {abs(c):.0%}" if c is not None else f"{nm}: compare the two years"
    return f"{say(nn, _chg(*n))}; {say(dnn, _chg(*dn))}. Business reason: "


def write_ratios(wb, ctx):
    d, act = ctx["data"], ctx["actual_years"]
    ws = wb.create_sheet("SchIII_Ratios")
    _title(ws, "Schedule III ratios with the 25% change test",
           f"Amounts in {ctx['unit']}. Schedule III gives no formulas; these follow common ICAI-guidance practice. Overwrite blue cells to match your client's basis.")
    rows = ratio_inputs(d, act)
    if not rows:
        _p(ws, "A4", "Needs two consecutive years.")
        return
    t, p = act[-1], act[-2]
    _head(ws, 4, ["Ratio", "Numerator", "Denominator", f"FY{t} numerator", f"FY{t} denominator", f"FY{t} ratio",
                  f"FY{p} numerator", f"FY{p} denominator", f"FY{p} ratio", "Change %", "Explain?", "Draft explanation (add the business reason)", "Note"])
    for i, (name, u, n, dn, nn, dnn, note) in enumerate(rows):
        r = 5 + i
        _p(ws, f"A{r}", name, bold=True, wrap=True); _p(ws, f"B{r}", nn, wrap=True); _p(ws, f"C{r}", dnn, wrap=True)
        for c, v in (("D", n[0]), ("E", dn[0]), ("G", n[1]), ("H", dn[1])):
            _p(ws, f"{c}{r}", v, NUM, color="0000FF")
        fmt = PCT if u == "%" else X
        for c, a, b in (("F", "D", "E"), ("I", "G", "H")):
            _p(ws, f"{c}{r}", f'=IF(OR({a}{r}="",{b}{r}="",{b}{r}=0),"n/a",{a}{r}/{b}{r})', fmt, bold=True)
        _p(ws, f"J{r}", f'=IF(OR(F{r}="n/a",I{r}="n/a",I{r}=0),"n/a",(F{r}-I{r})/ABS(I{r}))', PCT)
        _p(ws, f"K{r}", f'=IF(J{r}="n/a","n/a",IF(ABS(J{r})>0.25,"YES","No"))', bold=True)
        _p(ws, f"L{r}", _reason(n, dn, nn, dnn) if None not in n + dn else "", wrap=True)
        _p(ws, f"M{r}", note, wrap=True, color="595959")
        ws.row_dimensions[r].height = 42
        for c in "ADEFGHIJK":
            ws[f"{c}{r}"].alignment = Alignment(vertical="top", wrap_text=c == "A")
    ws.conditional_formatting.add(f"K5:K{4 + len(rows)}", CellIsRule(operator="equal", formula=['"YES"'], fill=RED))
    for c, w in dict(A=26, B=24, C=26, D=13, E=13, F=10, G=13, H=13, I=10, J=10, K=10, L=48, M=46).items():
        ws.column_dimensions[c].width = w
    ws.freeze_panes = "B5"


# ================================================================ CMA
def write_cma(wb, ctx, R, col, allyears, act, xr, C0):
    d = ctx["data"]
    ws = wb.create_sheet("CMA_Data")
    _title(ws, "CMA data - draft Forms II to VI for a bank working-capital proposal",
           f"Amounts in {ctx['unit']}. Audited years come from the report; projected years follow the Assumptions tab. Match line grouping to your bank's own format before submitting.")
    bs = [y for y in act if d.get("total_assets", {}).get(y) is not None][-2:]
    ys = bs + [y for y in allyears if y not in act]
    if not bs:
        _p(ws, "A4", "Needs a balance sheet.")
        return
    cl = {y: L(2 + i) for i, y in enumerate(ys)}
    last = bs[-1]
    M = lambda k, y: f"Model!{col[y]}{R[k]}"
    def A(k, y):
        y = y if y in bs else last                     # items the forecast holds flat
        return f"Actuals!{L(C0 + act.index(y))}{xr[k]}" if d.get(k, {}).get(y) is not None else "0"
    split = all(d.get(k, {}).get(y) is not None for k in ("total_current_assets", "total_current_liabilities") for y in bs)
    row, pos = {}, [4]

    def sect(t):
        _head(ws, pos[0], [t] + [f"FY{y} {'Audited' if y in bs else 'Projected'}" for y in ys]); pos[0] += 1

    def line(key, lab, fn, fmt=NUM, bold=False, blue=False):
        r = pos[0]; row[key] = r
        _p(ws, f"A{r}", lab, bold=bold, fill=SUB if bold else None)
        for i, y in enumerate(ys):
            v = fn(y, cl[y], cl[ys[i - 1]] if i else None)
            if v is not None:
                _p(ws, f"{cl[y]}{r}", v, fmt, bold, "0000FF" if blue else "000000", SUB if bold else None)
        pos[0] += 1

    c_ = lambda k, c: f"{c}{row[k]}"
    sect("FORM II - OPERATING STATEMENT")
    line("s", "Net sales / revenue from operations", lambda y, c, p: "=" + M("rev", y))
    line("g", "  Growth over previous year", lambda y, c, p: f"={c_('s', c)}/{c_('s', p)}-1" if p else None, PCT)
    line("co", "Cost of goods sold / services", lambda y, c, p: "=" + M("cogs", y))
    line("ox", "Other operating expenses", lambda y, c, p: f"={M('gp', y)}-{M('ebit', y)}")
    line("op", "Operating profit before interest", lambda y, c, p: f"={c_('s', c)}-{c_('co', c)}-{c_('ox', c)}", bold=True)
    line("fi", "Interest and finance costs", lambda y, c, p: "=" + M("int", y))
    line("oi", "Other income (net of other items)", lambda y, c, p: "=" + M("oi", y))
    line("pbt", "Profit before tax", lambda y, c, p: f"={c_('op', c)}-{c_('fi', c)}+{c_('oi', c)}", bold=True)
    line("tx", "Provision for tax", lambda y, c, p: "=" + M("tax", y))
    line("pat", "Net profit", lambda y, c, p: f"={c_('pbt', c)}-{c_('tx', c)}", bold=True)
    line("dv", "Dividend", lambda y, c, p: "=" + M("div", y))
    line("re", "Retained profit", lambda y, c, p: f"={c_('pat', c)}-{c_('dv', c)}")
    line("dep", "Memo: depreciation included above", lambda y, c, p: "=" + M("da", y))
    pos[0] += 1
    sect("FORM III - ANALYSIS OF BALANCE SHEET")
    line("bb", "Short-term borrowings from banks", lambda y, c, p: "=" + A("st_debt", y))
    line("cr", "Trade payables", lambda y, c, p: "=" + M("ap", y))
    line("ocl", "Other current liabilities", lambda y, c, p: (f"={A('total_current_liabilities', y)}-{A('payables', y)}-{A('st_debt', y)}" if split else 0))
    line("tcl", "Total current liabilities", lambda y, c, p: f"=SUM({c_('bb', c)}:{c_('ocl', c)})", bold=True)
    line("tl", "Term loans and other long-term borrowings", lambda y, c, p: f"={M('debt', y)}-{c_('bb', c)}")
    line("otl", "Other non-current liabilities", lambda y, c, p: f"={M('tl', y)}-{c_('tcl', c)}-{c_('tl', c)}")
    line("tol", "Total outside liabilities (TOL)", lambda y, c, p: f"={c_('tcl', c)}+{c_('tl', c)}+{c_('otl', c)}", bold=True)
    line("nw", "Net worth", lambda y, c, p: "=" + M("eq", y))
    line("tls", "Total liabilities", lambda y, c, p: f"={c_('tol', c)}+{c_('nw', c)}", bold=True)
    line("ca1", "Cash and bank balances", lambda y, c, p: "=" + M("cash", y))
    line("inv", "Current investments and other bank balances", lambda y, c, p: "=" + M("sec", y))
    line("rec", "Trade receivables", lambda y, c, p: "=" + M("ar", y))
    line("stk", "Inventory", lambda y, c, p: "=" + M("inv", y))
    line("oca", "Other current assets", lambda y, c, p: (f"={A('total_current_assets', y)}-{A('cash', y)}-{A('securities', y)}-{A('receivables', y)}-{A('inventory', y)}" if split else 0))
    line("tca", "Total current assets", lambda y, c, p: f"=SUM({c_('ca1', c)}:{c_('oca', c)})", bold=True)
    line("nb", "Net block (property, plant and equipment)", lambda y, c, p: "=" + M("ppe", y))
    line("nca", "Other non-current assets", lambda y, c, p: f"={M('ta', y)}-{c_('tca', c)}-{c_('nb', c)}")
    line("tas", "Total assets", lambda y, c, p: f"={c_('tca', c)}+{c_('nb', c)}+{c_('nca', c)}", bold=True)
    line("dif", "Difference (should be zero, small rounding is fine)", lambda y, c, p: f"=ROUND({c_('tas', c)}-{c_('tls', c)},2)")
    line("tnw", "Tangible net worth (TNW)", lambda y, c, p: f"={c_('nw', c)}-{A('intangibles', y)}")
    line("nwc", "Net working capital", lambda y, c, p: f"={c_('tca', c)}-{c_('tcl', c)}")
    line("cur", "Current ratio (banks commonly look for 1.33)", lambda y, c, p: f"=IF({c_('tcl', c)}=0,0,{c_('tca', c)}/{c_('tcl', c)})", X)
    line("tt", "TOL / TNW (banks commonly look for below 3)", lambda y, c, p: f"=IF({c_('tnw', c)}=0,0,{c_('tol', c)}/{c_('tnw', c)})", X)
    pos[0] += 1
    sect("FORM IV - HOLDING LEVELS (DAYS)")
    line("d1", "Inventory (days of cost of goods sold)", lambda y, c, p: f"=IF({c_('co', c)}=0,0,{c_('stk', c)}/{c_('co', c)}*365)", "0")
    line("d2", "Trade receivables (days of sales)", lambda y, c, p: f"=IF({c_('s', c)}=0,0,{c_('rec', c)}/{c_('s', c)}*365)", "0")
    line("d3", "Trade payables (days of cost of goods sold)", lambda y, c, p: f"=IF({c_('co', c)}=0,0,{c_('cr', c)}/{c_('co', c)}*365)", "0")
    pos[0] += 1
    sect("FORM V - MAXIMUM PERMISSIBLE BANK FINANCE (MPBF)")
    line("m1", "1. Total current assets", lambda y, c, p: f"={c_('tca', c)}")
    line("m2", "2. Current liabilities other than bank borrowings", lambda y, c, p: f"={c_('tcl', c)}-{c_('bb', c)}")
    line("m3", "3. Working capital gap (1 - 2)", lambda y, c, p: f"={c_('m1', c)}-{c_('m2', c)}", bold=True)
    line("m4", "4. Minimum margin: 25% of current assets", lambda y, c, p: f"=0.25*{c_('m1', c)}")
    line("m5", "5. Actual / projected net working capital", lambda y, c, p: f"={c_('nwc', c)}")
    line("m6", "MPBF - Tandon method II: 3 less higher of 4 and 5", lambda y, c, p: f"=MAX(0,{c_('m3', c)}-MAX({c_('m4', c)},{c_('m5', c)}))", bold=True)
    line("m7", "Bank borrowings above MPBF", lambda y, c, p: f"=MAX(0,{c_('bb', c)}-{c_('m6', c)})")
    line("m8", "Turnover (Nayak) method: 20% of sales, for eligible small limits", lambda y, c, p: f"=0.2*{c_('s', c)}")
    pos[0] += 1
    sect("FORM VI - FUND FLOW STATEMENT")
    f = lambda e: (lambda y, c, p: ("=" + e(c, p)) if p else None)
    dl = lambda k, c, p: f"({c_(k, c)}-{c_(k, p)})"
    line("f1", "Net profit", f(lambda c, p: c_("pat", c)))
    line("f2", "Depreciation", f(lambda c, p: c_("dep", c)))
    line("f3", "Increase in long-term liabilities", f(lambda c, p: f"{dl('tl', c, p)}+{dl('otl', c, p)}"))
    line("f4", "Other changes in net worth", f(lambda c, p: f"{dl('nw', c, p)}-{c_('pat', c)}+{c_('dv', c)}"))
    line("fs", "Long-term sources", f(lambda c, p: f"SUM({c_('f1', c)}:{c_('f4', c)})"), bold=True)
    line("u1", "Increase in net block before depreciation", f(lambda c, p: f"{dl('nb', c, p)}+{c_('dep', c)}"))
    line("u2", "Increase in other non-current assets", f(lambda c, p: dl("nca", c, p)))
    line("u3", "Dividend", f(lambda c, p: c_("dv", c)))
    line("fu", "Long-term uses", f(lambda c, p: f"SUM({c_('u1', c)}:{c_('u3', c)})"), bold=True)
    line("ls", "Long-term surplus / (deficit)", f(lambda c, p: f"{c_('fs', c)}-{c_('fu', c)}"), bold=True)
    line("w1", "Increase in current assets", f(lambda c, p: dl("tca", c, p)))
    line("w2", "Increase in current liabilities other than bank borrowings", f(lambda c, p: dl("m2", c, p)))
    line("w3", "Increase in bank borrowings", f(lambda c, p: dl("bb", c, p)))
    line("wc", "Fund flow check (should be zero, small rounding is fine)", f(lambda c, p: f"ROUND({c_('ls', c)}-{c_('w1', c)}+{c_('w2', c)}+{c_('w3', c)},2)"), bold=True)
    pos[0] += 1
    notes = ["Notes",
             "Form I (existing and proposed limits) is not drafted: it needs the client's sanction letters.",
             "Projected years hold borrowings and other balances flat. Enter the proposed limits and repayment schedule before use.",
             "Term-loan instalments due within 12 months stay with short-term borrowings if the report shows them there."]
    if not split:
        notes.append("Current totals were not found in the report, so 'other' current lines show zero and Form V is incomplete.")
    if ctx.get("financial_co"):
        notes.append("This looks like a bank, NBFC or financial company. MPBF and working-capital holding levels do not apply to it.")
    for i, n in enumerate(notes):
        _p(ws, f"A{pos[0] + i}", n, bold=i == 0, color="595959")
    ws.column_dimensions["A"].width = 60
    for c in cl.values():
        ws.column_dimensions[c].width = 15
    ws.freeze_panes = "B4"
    return row


# ================================================================ audit planning
def write_planning(wb, ctx, act, xr, C0):
    d = ctx["data"]; t = act[-1]; p = act[-2] if len(act) > 1 else None
    ws = wb.create_sheet("Audit_Planning")
    _title(ws, "Audit planning - materiality and analytical review",
           f"Amounts in {ctx['unit']}. SA 320 and SA 520 set no fixed percentages: the blue ones are common starting points. Use your judgement and document it.")
    ref = lambda k, y: f"=Actuals!{L(C0 + act.index(y))}{xr[k]}" if d.get(k, {}).get(y) is not None else None
    _head(ws, 4, ["Benchmark", f"FY{t} amount", "Percentage", "Materiality"])
    for i, (lab, k, pc) in enumerate([("1  Profit before tax", "pretax", .05), ("2  Revenue", "revenue", .005), ("3  Total assets", "total_assets", .01), ("4  Net worth", "equity", .02)]):
        r = 5 + i
        _p(ws, f"A{r}", lab); _p(ws, f"B{r}", ref(k, t), NUM); _p(ws, f"C{r}", pc, "0.0%", color="0000FF")
        _p(ws, f"D{r}", f'=IF(B{r}="",0,ABS(B{r})*C{r})', NUM)
    loss = (d.get("pretax", {}).get(t) or 0) <= 0
    _p(ws, "A10", "Chosen benchmark (1-4)", bold=True); _p(ws, "B10", 2 if loss else 1, "0", True, "0000FF", YEL)
    _p(ws, "C10", "Revenue suggested because there is no profit" if loss else "Change if profit is volatile or close to nil", color="595959")
    _p(ws, "A11", "Overall materiality", bold=True); _p(ws, "B11", "=INDEX(D5:D8,B10)", NUM, True)
    _p(ws, "A12", "Performance materiality"); _p(ws, "B12", "=B11*C12", NUM); _p(ws, "C12", .75, "0%", color="0000FF")
    _p(ws, "A13", "Clearly trivial threshold"); _p(ws, "B13", "=B11*C13", NUM); _p(ws, "C13", .05, "0%", color="0000FF")
    _p(ws, "A14", "Percentage change that needs a look"); _p(ws, "B14", .10, "0%", color="0000FF")
    if not p:
        return
    Q = {"revenue": "Price, volume or new customers? Test cut-off around year-end.", "cogs": "Does it move with revenue? Check input prices and stock valuation.",
         "interest_expense": "Recompute on average borrowings.", "da": "Recompute; check additions and useful lives.", "tax": "Prepare a rate reconciliation; check deferred tax.",
         "receivables": "Get the ageing; test receipts after year-end.", "inventory": "Attend the count; test slow-moving stock.", "payables": "Look for unrecorded liabilities; check dues to micro and small suppliers.",
         "debt": "Agree to bank confirmations and charge records.", "ppe": "Vouch additions; check capitalisation and title deeds.", "cash": "Get direct bank confirmations.",
         "securities": "Confirm holdings; check valuation.", "intangibles": "Test for impairment.", "equity": "Reconcile the statement of changes in equity.", "cfo": "Why does cash differ from profit?"}
    names = {"revenue": "Revenue from operations", "cogs": "Cost of goods sold / services", "da": "Depreciation and amortisation", "interest_expense": "Finance costs", "pretax": "Profit before tax",
             "tax": "Tax expense", "net_income": "Profit after tax", "receivables": "Trade receivables", "inventory": "Inventories", "payables": "Trade payables", "cash": "Cash and cash equivalents",
             "securities": "Current investments and bank balances", "ppe": "Property, plant and equipment", "intangibles": "Goodwill and intangibles", "debt": "Borrowings", "equity": "Net worth", "cfo": "Cash from operations"}
    _head(ws, 16, ["Analytical review", f"FY{t}", f"FY{p}", "Change", "Change %", "Investigate?", "Suggested question"])
    r = 17
    for k, n in names.items():
        if ref(k, t) is None or ref(k, p) is None:
            continue
        _p(ws, f"A{r}", n); _p(ws, f"B{r}", ref(k, t), NUM); _p(ws, f"C{r}", ref(k, p), NUM)
        _p(ws, f"D{r}", f"=B{r}-C{r}", NUM); _p(ws, f"E{r}", f'=IF(C{r}=0,"new",D{r}/ABS(C{r}))', PCT)
        _p(ws, f"F{r}", f'=IF(AND(ABS(D{r})>$B$12,IF(E{r}="new",TRUE,ABS(E{r})>$B$14)),"YES","No")', bold=True)
        _p(ws, f"G{r}", Q.get(k, "Explain the main driver."))
        r += 1
    ws.conditional_formatting.add(f"F17:F{r}", CellIsRule(operator="equal", formula=['"YES"'], fill=RED))
    for c, w in dict(A=40, B=16, C=16, D=16, E=12, F=14, G=70).items():
        ws.column_dimensions[c].width = w


def insights(d, act, unit):
    """Extra plain-English findings for the Insights tab."""
    out, t = [], act[-1]
    ch = big_changes(d, act)
    if ch:
        out.append(f"{len(ch)} Schedule III ratio(s) moved more than 25% and need an explanation: "
                   + ", ".join(f"{n} ({c:+.0%})" for n, c in ch) + ". Drafts are on the SchIII_Ratios tab.")
    ms = d.get("msme_payables", {}).get(t)
    if ms:
        out.append(f"Dues to micro and small enterprises were {ms:,.2f} {unit} at year-end. Check the ageing against the 15/45-day limit: late payments "
                   "can be disallowed for income tax (section 43B(h); section 37(2)(g) of the Income-tax Act 2025 from tax year 2026-27).")
    return out


# ================================================================ Indian wording
INDIA = {"Cost of revenue": "Cost of goods sold / services", "Revenue": "Revenue from operations", "Operating income (EBIT)": "Operating profit (EBIT)",
         "Interest expense": "Finance costs", "Income before tax": "Profit before tax", "Income tax": "Tax expense", "Net income": "Profit after tax",
         "Receivables": "Trade receivables", "Inventory": "Inventories", "Payables": "Trade payables", "Net PP&E": "Property, plant and equipment",
         "Total debt": "Total borrowings", "Total equity": "Net worth (total equity)", "D&A": "Depreciation and amortisation",
         "D&A (inside expenses)": "Depreciation (inside expenses)", "SG&A": "Selling, general and administrative", "Capex": "Capital expenditure",
         "Cash & equivalents": "Cash and cash equivalents", "Marketable securities / investments": "Current investments and other bank balances",
         "Retained earnings / other equity": "Other equity / reserves and surplus", "Stock-based comp": "Employee share-based payments",
         "Diluted shares": "Diluted number of shares", "Diluted EPS": "Diluted EPS (Rs)", "Gross profit = revenue - COGS (vs report)": "Gross profit = revenue - cost (vs report)",
         "Net income = pretax - tax (vs report)": "PAT = PBT - tax (vs report)", "Pretax - Tax = Net income": "PBT - tax = PAT",
         "Research & development": "Research and development", "Income tax expense": "Tax expense"}


def indian_wording(wb):
    for ws in wb.worksheets:
        if ws.title in ("Extracted", "Audit_Log"):
            continue
        for row in ws.iter_rows(max_col=1):
            if isinstance(row[0].value, str) and row[0].value in INDIA:
                row[0].value = INDIA[row[0].value]


def is_financial_company(text):
    """True for a page that says the company itself is a bank, NBFC, insurer or custodian (they use other formats).
    Every audit report mentions "Non-Banking Financial Company" to say it does NOT apply, so denials are skipped."""
    import re
    rx = (r"(the\s+company|the\s+bank|it)\s+is\s+(a|an|registered\s+as\s+an?|registered\s+with\s+the\s+reserve\s+bank\s+of\s+india\s+as\s+an?)\s+"
          r"([\w\-]+[\s,]+){0,6}?(NBFC|non.?banking\s+financ\w+|housing\s+finance\s+company|insurance\s+company|banking\s+company)\b"
          r"|banking\s+regulation\s+act,?\s+1949|registered\s+(with\s+SEBI\s+)?as\s+(a\s+)?custodian|custodian\s+of\s+securities")
    return any(not re.search(r"\bnot\b|\bno\b", m.group(0), re.I) for m in re.finditer(rx, text, re.I))

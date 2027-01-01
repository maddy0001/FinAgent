"""
model_writer.py - writes the linked 5-year financial model with real Excel formulas.

Sheets: Summary | Assumptions | Actuals | Model | Valuation | Checks | Extracted | Audit_Log
Conventions: blue = hard-coded input, black = formula, green = link to another sheet,
yellow fill = key lever. Costs, capex and dividends are stored as positive magnitudes.
"""
from openpyxl import Workbook
from openpyxl.chart import BarChart, LineChart, Reference
from openpyxl.comments import Comment
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter as L
from openpyxl.worksheet.datavalidation import DataValidation

F = "Arial"
BLUE, GREEN, BLACK, WHITE = "0000FF", "008000", "000000", "FFFFFF"
NAVY = "1F3864"
NUM = '#,##0;(#,##0);"-"'
NUM2 = '#,##0.00;(#,##0.00);"-"'
PCT = '0.0%;(0.0%);"-"'
DAYS = '0.0;(0.0);"-"'
YELLOW = PatternFill("solid", fgColor="FFFF00")
HEAD = PatternFill("solid", fgColor=NAVY)
SUB = PatternFill("solid", fgColor="D9E1F2")
FC = PatternFill("solid", fgColor="F2F2F2")
thin = Side(style="thin", color="999999")

DRIVERS = [  # key, label, format, bull delta, bear delta
    ("growth", "Revenue growth", PCT, 0.05, -0.08),
    ("gm", "Gross margin", PCT, 0.015, -0.03),
    ("rnd", "R&D / revenue", PCT, 0.0, 0.0),
    ("sga", "SG&A / revenue", PCT, 0.0, 0.0),
    ("oth", "Other opex / revenue", PCT, 0.0, 0.0),
    ("da", "D&A / revenue", PCT, 0.0, 0.0),
    ("capex", "Capex / revenue", PCT, 0.004, 0.007),
    ("dso", "DSO, days", DAYS, 0, 0),
    ("dio", "DIO, days", DAYS, 0, 15),
    ("dpo", "DPO, days", DAYS, 0, 0),
]


def font(color=BLACK, bold=False, size=10, italic=False):
    return Font(name=F, color=color, bold=bold, size=size, italic=italic)


def setw(ws, widths):
    for c, w in widths.items():
        ws.column_dimensions[c].width = w


def title(ws, text, sub=None):
    ws["A1"] = text
    ws["A1"].font = Font(name=F, bold=True, size=14, color=NAVY)
    if sub:
        ws["A2"] = sub
        ws["A2"].font = font("595959", italic=True, size=9)
    ws.sheet_view.showGridLines = False


def put(ws, ref, value, fmt=None, color=BLACK, bold=False, fill=None):
    c = ws[ref]
    c.value = value
    c.font = font(color, bold)
    if fmt:
        c.number_format = fmt
    if fill:
        c.fill = fill
    return c


# ============================================================== python mirror
def project(base, a, shared, years=5):
    """Pure-python copy of the forecast formulas (used for the scenario snapshot + memo)."""
    rev, cogs = base["revenue"], base["cogs"]
    ar, inv, ap = base["receivables"], base["inventory"], base["payables"]
    ppe, debt, eq, cash = base["ppe"], base["debt"], base["equity"], base["cash"]
    out = []
    for t in range(years):
        rev = rev * (1 + a["growth"][t])
        cogs = rev * (1 - a["gm"][t])
        ebit = rev - cogs - rev * (a["rnd"][t] + a["sga"][t] + a["oth"][t])
        intr = debt * shared["int_rate"]
        pretax = ebit - intr + shared["other_income"]
        tax = max(pretax, 0) * shared["tax"]
        ni = pretax - tax
        da, capex = rev * a["da"][t], rev * a["capex"][t]
        nar, ninv, nap = rev * a["dso"][t] / 365, cogs * a["dio"][t] / 365, cogs * a["dpo"][t] / 365
        dnwc = (nar + ninv - nap) - (ar + inv - ap)
        div = max(ni, 0) * shared["payout"]
        cash = cash + ni + da - dnwc - capex - div
        ar, inv, ap = nar, ninv, nap
        ppe, eq = ppe + capex - da, eq + ni - div
        fcf = ebit * (1 - shared["tax"]) + da - capex - dnwc
        out.append(dict(rev=rev, ebit=ebit, ni=ni, fcf=fcf, da=da, cash=cash))
    return out


def dcf(rows, v, bridge, shares):
    w, g = v["wacc"], v["g"]
    pv = sum(r["fcf"] / (1 + w) ** (i + 1) for i, r in enumerate(rows))
    tv = rows[-1]["fcf"] * (1 + g) / (w - g) / (1 + w) ** len(rows)
    ev = pv + tv
    return ev, (ev + bridge) / shares if shares else None, tv / ev if ev else None


# ============================================================== main writer
def write_model(path, ctx):
    """ctx: dict built by finagent.py (data, years, sources, assumptions, audit, log, ...)."""
    global NUM
    d, unit = ctx["data"], ctx["unit"]
    big = max([abs(v) for v in d.get("revenue", {}).values()], default=0) >= 10000
    NUM = '#,##0;(#,##0);"-"' if big else '#,##0.00;(#,##0.00);"-"'          # keep paise-level detail for small companies
    act = ctx["actual_years"]                     # e.g. [2022..2026] (max 5)
    n = len(act)
    fyears = [act[-1] + i for i in range(1, 6)]
    allyears = act + fyears
    hdr = [f"FY{y}A" for y in act] + [f"FY{y}E" for y in fyears]
    C0 = 2                                         # first period column (B)
    col = {y: L(C0 + i) for i, y in enumerate(allyears)}
    fcols = [col[y] for y in fyears]
    lastA = col[act[-1]]

    wb = Workbook()
    S = wb.active; S.title = "Summary"
    A = wb.create_sheet("Assumptions")
    X = wb.create_sheet("Actuals")
    M = wb.create_sheet("Model")
    V = wb.create_sheet("Valuation")
    K = wb.create_sheet("Checks")
    E = wb.create_sheet("Extracted")
    G = wb.create_sheet("Audit_Log")
    for ws in wb.worksheets:
        ws.sheet_properties.tabColor = {"Summary": NAVY, "Assumptions": "FFC000", "Checks": "C00000"}.get(ws.title, "8EA9DB")

    # ---------------------------------------------------------- Actuals
    title(X, "Actuals - as extracted from the PDF", f"Unit: {unit}. Blue = number read from the report. Source page in column " + L(C0 + n) + ".")
    for i, h in enumerate([f"FY{y}A" for y in act]):
        put(X, f"{L(C0+i)}4", h, bold=True, color=WHITE, fill=HEAD)
    put(X, "A4", f"Line item ({unit})", bold=True, color=WHITE, fill=HEAD)
    put(X, f"{L(C0+n)}4", "Source (page and label in report)", bold=True, color=WHITE, fill=HEAD)
    xr = {}
    order = ["revenue", "cogs", "gross_profit", "rnd", "sga", "ebit", "interest_expense", "pretax", "tax",
             "net_income", "eps_diluted", "shares_diluted", "cash", "securities", "receivables", "inventory",
             "ppe", "total_assets", "payables", "debt", "total_liabilities", "equity", "cfo", "da", "capex",
             "dividends", "sbc", "total_current_assets", "total_current_liabilities", "st_debt", "intangibles",
             "retained_earnings", "buybacks"]
    labels = {"revenue": "Revenue", "cogs": "Cost of revenue", "gross_profit": "Gross profit",
              "rnd": "Research & development", "sga": "SG&A", "ebit": "Operating income (EBIT)",
              "interest_expense": "Interest expense", "pretax": "Income before tax", "tax": "Income tax",
              "net_income": "Net income", "eps_diluted": "Diluted EPS", "shares_diluted": "Diluted shares",
              "cash": "Cash & equivalents", "securities": "Marketable securities / investments",
              "receivables": "Receivables", "inventory": "Inventory", "ppe": "Net PP&E",
              "total_assets": "Total assets", "payables": "Payables", "debt": "Total debt",
              "total_liabilities": "Total liabilities", "equity": "Total equity",
              "cfo": "Cash from operations", "da": "D&A", "capex": "Capex", "dividends": "Dividends paid",
              "sbc": "Stock-based comp", "total_current_assets": "Total current assets",
              "total_current_liabilities": "Total current liabilities", "st_debt": "  of which short-term borrowings",
              "intangibles": "Goodwill & intangibles", "retained_earnings": "Retained earnings / other equity",
              "buybacks": "Share buybacks"}
    r = 5
    for k in order:
        put(X, f"A{r}", labels[k])
        for i, y in enumerate(act):
            v = d.get(k, {}).get(y)
            if v is not None:
                c = put(X, f"{L(C0+i)}{r}", v, NUM2 if k == "eps_diluted" else NUM, BLUE)
                if f"{k} {y}" in ctx["derived"]:
                    c.font = font(BLACK, italic=True)
                    c.comment = Comment("Derived from other reported lines (see Audit_Log)", "FinAgent")
        put(X, f"{L(C0+n)}{r}", "; ".join(ctx["sources"].get(k, []))[:250] or "not found in report", color="595959")
        xr[k] = r
        r += 1
    setw(X, {"A": 34, L(C0 + n): 70, **{L(C0 + i): 13 for i in range(n)}})
    X.freeze_panes = "B5"

    def xa(k, y):  # link to Actuals cell or None
        if d.get(k, {}).get(y) is None:
            return None
        return f"=Actuals!{L(C0 + act.index(y))}{xr[k]}"

    # ---------------------------------------------------------- Assumptions
    title(A, "Assumptions - edit blue cells", "Base rows are inputs. Bull / Bear = Base + the deltas in columns I:J. 'Active' feeds the model.")
    put(A, "A4", "Active scenario (1 Base, 2 Bull, 3 Bear)", bold=True)
    put(A, "C4", "=Summary!C5", "0", GREEN, True)
    put(A, "D4", '=CHOOSE(C4,"Base","Bull","Bear")', bold=True)
    put(A, "A6", "Driver", bold=True, color=WHITE, fill=HEAD)
    put(A, "B6", "Case", bold=True, color=WHITE, fill=HEAD)
    for i, y in enumerate(fyears):
        put(A, f"{L(3+i)}6", f"FY{y}E", bold=True, color=WHITE, fill=HEAD)
    put(A, "I6", "Bull delta", bold=True, color=WHITE, fill=HEAD)
    put(A, "J6", "Bear delta", bold=True, color=WHITE, fill=HEAD)
    arow = {}
    r = 7
    for key, lab, fmt, bd, brd in DRIVERS:
        base = ctx["assump"][key]
        put(A, f"A{r}", lab, bold=True); put(A, f"B{r}", "Base")
        for i in range(5):
            put(A, f"{L(3+i)}{r}", base[i], fmt, BLUE)
        put(A, f"I{r}", bd, fmt, BLUE); put(A, f"J{r}", brd, fmt, BLUE)
        for j, nm in enumerate(["Bull", "Bear"]):
            rr = r + 1 + j
            put(A, f"B{rr}", nm)
            for i in range(5):
                c = L(3 + i)
                put(A, f"{c}{rr}", f"={c}{r}+${'I' if j == 0 else 'J'}${r}", fmt)
        put(A, f"B{r+3}", "Active", bold=True)
        for i in range(5):
            c = L(3 + i)
            put(A, f"{c}{r+3}", f"=CHOOSE($C$4,{c}{r},{c}{r+1},{c}{r+2})", fmt, bold=True, fill=SUB)
        arow[key] = r + 3
        r += 5
    put(A, f"A{r}", "Why these base numbers", bold=True)
    put(A, f"A{r+1}", ctx.get("assump_reason", ""), color="595959")
    r += 3
    put(A, f"A{r}", "Shared assumptions", bold=True, color=WHITE, fill=HEAD); put(A, f"C{r}", "Value", bold=True, color=WHITE, fill=HEAD)
    put(A, f"D{r}", "Note", bold=True, color=WHITE, fill=HEAD)
    sh = ctx["shared"]
    shared_rows = [("tax", "Tax rate (earnings and NOPAT)", sh["tax"], PCT, "Last actual effective rate, bounded 10-35%"),
                   ("int_rate", "Interest rate on opening debt", sh["int_rate"], PCT, "Last actual interest / opening debt, bounded"),
                   ("payout", "Dividend payout of positive net income", sh["payout"], PCT, "Last actual dividends / net income"),
                   ("other_income", f"Other income per year ({unit})", sh["other_income"], NUM, "Held at the last actual level. Type 0 to leave it out."),
                   ("days", "Days in year", 365, "0", "Working-capital days convention"),
                   ("shares", "Shares for EPS and valuation", sh["shares"], NUM2, sh.get("shares_note", "")),
                   ("price", "Reference share price (optional)", sh.get("price"), NUM2, ctx.get("price_note") or "Enter a price to compare; blank = no comparison")]
    srow = {}
    for k, lab, v, fmt, note in shared_rows:
        r += 1
        put(A, f"A{r}", lab); put(A, f"C{r}", v, fmt, BLUE, fill=YELLOW if k in ("tax", "price") else None)
        put(A, f"D{r}", note, color="595959")
        srow[k] = f"Assumptions!$C${r}"
    r += 2
    put(A, f"A{r}", "Valuation inputs", bold=True, color=WHITE, fill=HEAD); put(A, f"C{r}", "Value", bold=True, color=WHITE, fill=HEAD)
    vr = ctx["val"]
    for k, lab, fmt in [("rf", "Risk-free rate", PCT), ("beta", "Equity beta", "0.00"), ("erp", "Equity risk premium", PCT),
                        ("kd", "Pretax cost of debt", PCT), ("we", "Equity weight", PCT), ("g", "Terminal growth", PCT)]:
        r += 1
        put(A, f"A{r}", lab); put(A, f"C{r}", vr[k], fmt, BLUE, fill=YELLOW if k == "g" else None)
        srow[k] = f"Assumptions!$C${r}"
    r += 1
    put(A, f"A{r}", "Debt weight"); put(A, f"C{r}", f"=1-{srow['we'].split('!')[1]}", PCT); srow["wd"] = f"Assumptions!$C${r}"
    setw(A, {"A": 40, "B": 9, "C": 11, "D": 11, "E": 11, "F": 11, "G": 11, "H": 3, "I": 11, "J": 11})
    A.freeze_panes = "C7"

    def act_ref(key, i):  # active driver for forecast year i
        return f"Assumptions!{L(3+i)}${arow[key]}"

    # ---------------------------------------------------------- Model
    title(M, f"Model - income statement, balance sheet, cash flow ({unit})",
          "Actual columns link to the Actuals tab (green). Forecast columns are formulas driven by the Active assumptions.")
    put(M, "A4", f"{unit}", bold=True, color=WHITE, fill=HEAD)
    for y, h in zip(allyears, hdr):
        put(M, f"{col[y]}4", h, bold=True, color=WHITE, fill=HEAD)
        M[f"{col[y]}4"].alignment = Alignment(horizontal="center")
    R = {}
    rowp = [5]

    def sect(name):
        r = rowp[0]; put(M, f"A{r}", name, bold=True, fill=SUB)
        for y in allyears:
            M[f"{col[y]}{r}"].fill = SUB
        rowp[0] += 1

    def line(key, lab, hist, fc, fmt=NUM, bold=False):
        """hist(y,c,p) / fc(i,y,c,p) return formula strings (or None)."""
        r = rowp[0]; R[key] = r
        put(M, f"A{r}", lab, bold=bold)
        for j, y in enumerate(allyears):
            c, p = col[y], (col[allyears[j - 1]] if j else None)
            if y in act:
                f = hist(y, c, p) if hist else None
                if f is not None:
                    put(M, f"{c}{r}", f, fmt, GREEN if str(f).startswith("=Actuals") else BLACK, bold)
            else:
                i = fyears.index(y)
                put(M, f"{c}{r}", fc(i, y, c, p), fmt, BLACK, bold)
                M[f"{c}{r}"].fill = FC
        rowp[0] += 1
        return r

    def ref(key, c):
        return f"{c}{R[key]}"

    def has(k, y):
        return d.get(k, {}).get(y) is not None

    sect("INCOME STATEMENT")
    line("rev", "Revenue", lambda y, c, p: xa("revenue", y), lambda i, y, c, p: f"={p}{R['rev']}*(1+{act_ref('growth', i)})", bold=True)
    line("growth", "  Growth %", lambda y, c, p: f"=IF({p}{R['rev']}>0,{c}{R['rev']}/{p}{R['rev']}-1,0)" if p else None,
         lambda i, y, c, p: f"={c}{R['rev']}/{p}{R['rev']}-1", PCT)
    line("cogs", "Cost of revenue", lambda y, c, p: xa("cogs", y), lambda i, y, c, p: f"={c}{R['rev']}*(1-{act_ref('gm', i)})")
    line("gp", "Gross profit", lambda y, c, p: f"={c}{R['rev']}-{c}{R['cogs']}", lambda i, y, c, p: f"={c}{R['rev']}-{c}{R['cogs']}", bold=True)
    line("gm", "  Gross margin %", lambda y, c, p: f"=IF({c}{R['rev']}<>0,{c}{R['gp']}/{c}{R['rev']},0)",
         lambda i, y, c, p: f"={c}{R['gp']}/{c}{R['rev']}", PCT)
    line("rnd", "Research & development", lambda y, c, p: xa("rnd", y) or "=0", lambda i, y, c, p: f"={c}{R['rev']}*{act_ref('rnd', i)}")
    line("sga", "SG&A", lambda y, c, p: xa("sga", y) or "=0", lambda i, y, c, p: f"={c}{R['rev']}*{act_ref('sga', i)}")
    line("oth", "Other operating expenses (residual)", lambda y, c, p: f"={c}{R['gp']}-{c}{R['rnd']}-{c}{R['sga']}-{c}{R['rnd']+3}",
         lambda i, y, c, p: f"={c}{R['rev']}*{act_ref('oth', i)}")
    line("ebit", "Operating income (EBIT)", lambda y, c, p: xa("ebit", y),
         lambda i, y, c, p: f"={c}{R['gp']}-{c}{R['rnd']}-{c}{R['sga']}-{c}{R['oth']}", bold=True)
    line("ebitm", "  EBIT margin %", lambda y, c, p: f"=IF({c}{R['rev']}<>0,{c}{R['ebit']}/{c}{R['rev']},0)",
         lambda i, y, c, p: f"={c}{R['ebit']}/{c}{R['rev']}", PCT)
    line("da", "D&A (inside expenses)", lambda y, c, p: xa("da", y) or "=0", lambda i, y, c, p: f"={c}{R['rev']}*{act_ref('da', i)}")
    line("ebitda", "EBITDA", lambda y, c, p: f"={c}{R['ebit']}+{c}{R['da']}", lambda i, y, c, p: f"={c}{R['ebit']}+{c}{R['da']}")
    line("int", "Interest expense", lambda y, c, p: xa("interest_expense", y) or "=0", lambda i, y, c, p: f"={p}{{DEBT}}*{srow['int_rate']}")
    line("oi", "Other income, net", lambda y, c, p: (f"={c}{{PRETAX}}-{c}{R['ebit']}+{c}{R['int']}" if has("pretax", y) else "=0"),
         lambda i, y, c, p: f"={srow['other_income']}")
    line("pretax", "Income before tax", lambda y, c, p: xa("pretax", y) or f"={c}{R['ebit']}-{c}{R['int']}+{c}{R['oi']}",
         lambda i, y, c, p: f"={c}{R['ebit']}-{c}{R['int']}+{c}{R['oi']}", bold=True)
    line("tax", "Income tax", lambda y, c, p: xa("tax", y), lambda i, y, c, p: f"=MAX({c}{R['pretax']},0)*{srow['tax']}")
    line("ni", "Net income", lambda y, c, p: xa("net_income", y), lambda i, y, c, p: f"={c}{R['pretax']}-{c}{R['tax']}", bold=True)
    line("shares", "Diluted shares", lambda y, c, p: xa("shares_diluted", y), lambda i, y, c, p: f"={srow['shares']}")
    line("eps", "Diluted EPS", lambda y, c, p: xa("eps_diluted", y), lambda i, y, c, p: f"={c}{R['ni']}/{c}{R['shares']}", NUM2)

    sect("BALANCE SHEET (simplified, ties to reported totals)")
    bs = lambda k: (lambda y, c, p: xa(k, y))
    line("cash", "Cash & equivalents", bs("cash"), lambda i, y, c, p: f"={c}{{ENDCASH}}")
    line("sec", "Marketable securities / investments", lambda y, c, p: (xa("securities", y) or "=0") if has("total_assets", y) else None,
         lambda i, y, c, p: f"={p}{R['sec']}")
    line("ar", "Receivables", bs("receivables"), lambda i, y, c, p: f"={c}{R['rev']}*{act_ref('dso', i)}/{srow['days']}")
    line("inv", "Inventory", lambda y, c, p: (xa("inventory", y) or "=0") if has("total_assets", y) else None,
         lambda i, y, c, p: f"={c}{R['cogs']}*{act_ref('dio', i)}/{srow['days']}")
    line("ppe", "Net PP&E", bs("ppe"), lambda i, y, c, p: f"={p}{R['ppe']}+{c}{{CAPEX}}-{c}{R['da']}")
    line("oa", "Other assets (residual)", lambda y, c, p: (f"={c}{{TA_ACT}}-SUM({c}{R['cash']}:{c}{R['ppe']})" if has("total_assets", y) else None),
         lambda i, y, c, p: f"={p}{R['oa']}")
    line("ta", "Total assets", lambda y, c, p: (f"=SUM({c}{R['cash']}:{c}{R['oa']})" if has("total_assets", y) else None),
         lambda i, y, c, p: f"=SUM({c}{R['cash']}:{c}{R['oa']})", bold=True)
    line("ap", "Payables", bs("payables"), lambda i, y, c, p: f"={c}{R['cogs']}*{act_ref('dpo', i)}/{srow['days']}")
    line("debt", "Total debt", lambda y, c, p: (xa("debt", y) or "=0") if has("total_assets", y) else None, lambda i, y, c, p: f"={p}{R['debt']}")
    line("ol", "Other liabilities (residual)", lambda y, c, p: (f"={c}{{TL_ACT}}-{c}{R['ap']}-{c}{R['debt']}" if has("total_assets", y) else None),
         lambda i, y, c, p: f"={p}{R['ol']}")
    line("tl", "Total liabilities", lambda y, c, p: (f"=SUM({c}{R['ap']}:{c}{R['ol']})" if has("total_assets", y) else None),
         lambda i, y, c, p: f"=SUM({c}{R['ap']}:{c}{R['ol']})", bold=True)
    line("eq", "Total equity", bs("equity"), lambda i, y, c, p: f"={p}{R['eq']}+{c}{R['ni']}-{c}{{DIV}}", bold=True)
    line("bchk", "Balance check (A - L - E)", lambda y, c, p: (f"={c}{R['ta']}-{c}{R['tl']}-{c}{R['eq']}" if has("total_assets", y) else None),
         lambda i, y, c, p: f"={c}{R['ta']}-{c}{R['tl']}-{c}{R['eq']}", NUM2)

    sect("WORKING CAPITAL & SCHEDULES")
    bsy = lambda y: has("total_assets", y)
    line("nwc", "Operating NWC (AR + Inv - AP)", lambda y, c, p: (f"={c}{R['ar']}+{c}{R['inv']}-{c}{R['ap']}" if bsy(y) else None),
         lambda i, y, c, p: f"={c}{R['ar']}+{c}{R['inv']}-{c}{R['ap']}")
    line("dnwc", "Increase in operating NWC", lambda y, c, p: (f"={c}{R['nwc']}-{p}{R['nwc']}" if p and bsy(y) and bsy(allyears[allyears.index(y)-1]) else None),
         lambda i, y, c, p: f"={c}{R['nwc']}-{p}{R['nwc']}")
    line("dso", "  DSO, days", lambda y, c, p: (f"=IF({c}{R['rev']}<>0,{c}{R['ar']}/{c}{R['rev']}*365,0)" if bsy(y) else None),
         lambda i, y, c, p: f"={c}{R['ar']}/{c}{R['rev']}*{srow['days']}", DAYS)
    line("dio", "  DIO, days", lambda y, c, p: (f"=IF({c}{R['cogs']}<>0,{c}{R['inv']}/{c}{R['cogs']}*365,0)" if bsy(y) else None),
         lambda i, y, c, p: f"={c}{R['inv']}/{c}{R['cogs']}*{srow['days']}", DAYS)
    line("dpo", "  DPO, days", lambda y, c, p: (f"=IF({c}{R['cogs']}<>0,{c}{R['ap']}/{c}{R['cogs']}*365,0)" if bsy(y) else None),
         lambda i, y, c, p: f"={c}{R['ap']}/{c}{R['cogs']}*{srow['days']}", DAYS)
    line("capex", "Capex", lambda y, c, p: xa("capex", y), lambda i, y, c, p: f"={c}{R['rev']}*{act_ref('capex', i)}")
    line("div", "Dividends", lambda y, c, p: xa("dividends", y) or "=0", lambda i, y, c, p: f"=MAX({c}{R['ni']},0)*{srow['payout']}")

    sect("CASH FLOW STATEMENT")
    line("cf_ni", "Net income", None, lambda i, y, c, p: f"={c}{R['ni']}")
    line("cf_da", "Add: D&A", None, lambda i, y, c, p: f"={c}{R['da']}")
    line("cf_nwc", "Less: increase in operating NWC", None, lambda i, y, c, p: f"=-{c}{R['dnwc']}")
    line("cfo", "Cash from operations", lambda y, c, p: xa("cfo", y), lambda i, y, c, p: f"=SUM({c}{R['cf_ni']}:{c}{R['cf_nwc']})", bold=True)
    line("cfi", "Investing cash flow (-capex)", lambda y, c, p: (f"=-{c}{R['capex']}" if has("capex", y) else None), lambda i, y, c, p: f"=-{c}{R['capex']}")
    line("cff", "Financing cash flow (-dividends)", None, lambda i, y, c, p: f"=-{c}{R['div']}")
    line("open", "Opening cash", None, lambda i, y, c, p: f"={p}{R['cash']}")
    line("endcash", "Ending cash", None, lambda i, y, c, p: f"={c}{R['open']}+{c}{R['cfo']}+{c}{R['cfi']}+{c}{R['cff']}", bold=True)
    line("fcf_simple", "Memo: CFO - capex", lambda y, c, p: (f"={c}{R['cfo']}-{c}{R['capex']}" if has("cfo", y) and has("capex", y) else None),
         lambda i, y, c, p: f"={c}{R['cfo']}+{c}{R['cfi']}")

    # resolve forward references written as {NAME}
    extra = {"DEBT": R["debt"], "PRETAX": R["pretax"], "ENDCASH": R["endcash"], "CAPEX": R["capex"], "DIV": R["div"]}
    ta_row = xr["total_assets"]; tl_row = xr["total_liabilities"]
    for row in M.iter_rows(min_row=5, max_row=rowp[0]):
        for c in row:
            if isinstance(c.value, str) and "{" in c.value:
                v = c.value
                for k2, rr in extra.items():
                    v = v.replace("{" + k2 + "}", str(rr))
                colL = c.column_letter
                if "{TA_ACT}" in v or "{TL_ACT}" in v:
                    y = allyears[c.column - C0]
                    ac = L(C0 + act.index(y))
                    v = v.replace(f"{colL}{{TA_ACT}}", f"Actuals!{ac}{ta_row}").replace(f"{colL}{{TL_ACT}}", f"Actuals!{ac}{tl_row}")
                c.value = v
    setw(M, {"A": 38, **{col[y]: 12 for y in allyears}})
    M.freeze_panes = "B5"

    # ---------------------------------------------------------- Valuation
    title(V, f"Valuation - unlevered DCF ({unit}, per-share in currency units)", "Year-end discounting, periods 1-5. Inputs live on Assumptions.")
    put(V, "A4", "Cost of capital", bold=True, color=WHITE, fill=HEAD); put(V, "B4", "", fill=HEAD)
    rows = [("Cost of equity", f"={srow['rf']}+{srow['beta']}*{srow['erp']}"),
            ("After-tax cost of debt", f"={srow['kd']}*(1-{srow['tax']})"),
            ("WACC", f"={srow['we']}*B5+{srow['wd']}*B6"),
            ("Terminal growth", f"={srow['g']}")]
    for i, (lab, f) in enumerate(rows):
        put(V, f"A{5+i}", lab, bold=lab == "WACC"); put(V, f"B{5+i}", f, PCT, GREEN if "Assump" in f and "*" not in f else BLACK, lab == "WACC")
    WACC, TG = "$B$7", "$B$8"
    put(V, "A10", f"Free cash flow ({unit})", bold=True, color=WHITE, fill=HEAD)
    for i, y in enumerate(fyears):
        put(V, f"{L(2+i)}10", f"FY{y}E", bold=True, color=WHITE, fill=HEAD)
    vrows = [("EBIT", lambda c: f"=Model!{c}{R['ebit']}"), ("Less: tax on EBIT", lambda c: f"=-B11_*{srow['tax']}"),
             ("NOPAT", None), ("Add: D&A", lambda c: f"=Model!{c}{R['da']}"), ("Less: capex", lambda c: f"=-Model!{c}{R['capex']}"),
             ("Less: increase in NWC", lambda c: f"=-Model!{c}{R['dnwc']}"), ("Unlevered FCF", None),
             ("Period", None), ("Discount factor", None), ("PV of FCF", None)]
    for j, (lab, fn) in enumerate(vrows):
        r = 11 + j
        put(V, f"A{r}", lab, bold=lab in ("NOPAT", "Unlevered FCF", "PV of FCF"))
        for i, y in enumerate(fyears):
            vc, mc = L(2 + i), fcols[i]
            if lab == "EBIT": f = fn(mc)
            elif lab == "Less: tax on EBIT": f = f"=-{vc}11*{srow['tax']}"
            elif lab == "NOPAT": f = f"={vc}11+{vc}12"
            elif lab == "Unlevered FCF": f = f"=SUM({vc}13:{vc}16)"
            elif lab == "Period": f = i + 1
            elif lab == "Discount factor": f = f"=1/(1+{WACC})^{vc}18"
            elif lab == "PV of FCF": f = f"={vc}17*{vc}19"
            else: f = fn(mc)
            fmt = "0" if lab == "Period" else ("0.0000" if lab == "Discount factor" else NUM)
            put(V, f"{vc}{r}", f, fmt, BLUE if lab == "Period" else (GREEN if str(f).startswith("=Model") or str(f).startswith("=-Model") else BLACK),
                lab in ("NOPAT", "Unlevered FCF", "PV of FCF"))
    br = [("Sum of PV of FCF", "=SUM(B20:F20)", NUM),
          ("Terminal value (Gordon growth)", f"=F17*(1+{TG})/({WACC}-{TG})", NUM),
          ("PV of terminal value", "=B23*F19", NUM),
          ("Enterprise value", "=B22+B24", NUM),
          ("Add: cash", f"=Model!{lastA}{R['cash']}", NUM),
          ("Add: marketable securities / investments", f"=Model!{lastA}{R['sec']}", NUM),
          ("Less: debt", f"=-Model!{lastA}{R['debt']}", NUM),
          ("Equity value", "=SUM(B25:B28)", NUM),
          ("Shares", f"={srow['shares']}", NUM2),
          ("Value per share", "=IF(B30>0,B29/B30,0)", NUM2),
          ("Reference price", f"=IF({srow['price']}>0,{srow['price']},0)", NUM2),
          ("Upside / (downside) vs reference", "=IF(B32>0,B31/B32-1,0)", PCT),
          ("PV of terminal value as % of EV", "=IF(B25<>0,B24/B25,0)", PCT),
          ("Implied EV / final-year EBITDA (x)", f"=IF(Model!{fcols[-1]}{R['ebitda']}<>0,B23/Model!{fcols[-1]}{R['ebitda']},0)", '0.0"x"')]
    for i, (lab, f, fmt) in enumerate(br):
        r = 22 + i
        put(V, f"A{r}", lab, bold=lab in ("Enterprise value", "Equity value", "Value per share"))
        put(V, f"B{r}", f, fmt, GREEN if "Model!" in f and f.count("!") == 1 and "IF" not in f else BLACK,
            lab in ("Enterprise value", "Equity value", "Value per share"), YELLOW if lab == "Value per share" else None)
    # sensitivity: explicit formulas, operating cash flows fixed
    put(V, "D22", "Sensitivity: value per share", bold=True)
    put(V, "D23", "WACC \u2193 / g \u2192", bold=True)
    gs = [-0.01, -0.005, 0, 0.005, 0.01]; ws_ = [-0.02, -0.01, 0, 0.01, 0.02]
    for j, dg in enumerate(gs):
        put(V, f"{L(5+j)}23", f"={TG}+({dg})", PCT, bold=True, fill=SUB)
    for i, dw in enumerate(ws_):
        r = 24 + i
        put(V, f"D{r}", f"={WACC}+({dw})", PCT, bold=True, fill=SUB)
        for j in range(5):
            gc = f"{L(5+j)}$23"; wc = f"$D{r}"
            f = (f'=IF({wc}<={gc},"INVALID",(SUMPRODUCT($B$17:$F$17,1/(1+{wc})^$B$18:$F$18)'
                 f"+$F$17*(1+{gc})/({wc}-{gc})/(1+{wc})^5+$B$26+$B$27+$B$28)/$B$30)")
            put(V, f"{L(5+j)}{r}", f, NUM2, fill=YELLOW if (i == 2 and j == 2) else None)
    put(V, "D30", "Centre cell must equal Value per share:", color="595959")
    put(V, "I30", "=IF(ABS(G26-B31)<0.01,\"OK\",\"MISMATCH\")", bold=True)
    setw(V, {"A": 40, "B": 14, "C": 13, "D": 14, "E": 12, "F": 12, "G": 12, "H": 12, "I": 12})

    # ---------------------------------------------------------- Checks
    title(K, "Checks - the model audits itself", "Formula checks recalculate live; extraction checks were run by the agent on the PDF numbers.")
    put(K, "A4", "Live model check", bold=True, color=WHITE, fill=HEAD)
    for y, h in zip(allyears, hdr):
        put(K, f"{col[y]}4", h, bold=True, color=WHITE, fill=HEAD)
    live = [("Balance sheet ties (rounding up to 0.05 allowed)", lambda y, c: f'=IF(ABS(Model!{c}{R["bchk"]})<=0.05,"PASS","FAIL")' if (y in fyears or has("total_assets", y)) else None),
            ("Cash: CF ending cash = BS cash", lambda y, c: f'=IF(ABS(Model!{c}{R["endcash"]}-Model!{c}{R["cash"]})<0.01,"PASS","FAIL")' if y in fyears else None),
            ("PP&E roll-forward", lambda y, c: f'=IF(ABS(Model!{c}{R["ppe"]}-(Model!{L(C0+allyears.index(y)-1)}{R["ppe"]}+Model!{c}{R["capex"]}-Model!{c}{R["da"]}))<0.01,"PASS","FAIL")' if y in fyears else None),
            ("Equity roll-forward", lambda y, c: f'=IF(ABS(Model!{c}{R["eq"]}-(Model!{L(C0+allyears.index(y)-1)}{R["eq"]}+Model!{c}{R["ni"]}-Model!{c}{R["div"]}))<0.01,"PASS","FAIL")' if y in fyears else None),
            ("Gross profit = revenue - COGS (vs report)", lambda y, c: (f'=IF(ABS(Model!{c}{R["gp"]}-Actuals!{L(C0+act.index(y))}{xr["gross_profit"]})<=MAX(1.5,0.005*ABS(Model!{c}{R["gp"]})),"PASS","FAIL")' if y in act and has("gross_profit", y) and has("cogs", y) and f"gross_profit {y}" not in ctx["derived"] else None)),
            ("Net income = pretax - tax (vs report)", lambda y, c: (f'=IF(ABS(Model!{c}{R["pretax"]}-Model!{c}{R["tax"]}-Model!{c}{R["ni"]})<=MAX(1.5,0.005*ABS(Model!{c}{R["ni"]})),"PASS","FAIL")' if y in act and has("pretax", y) and has("tax", y) and has("net_income", y) and not has("pat_continuing", y) else None))]
    r = 5
    status_cells = []
    for lab, fn in live:
        put(K, f"A{r}", lab)
        for y in allyears:
            f = fn(y, col[y])
            if f:
                put(K, f"{col[y]}{r}", f, bold=True); status_cells.append(f"{col[y]}{r}")
        r += 1
    put(K, f"A{r}", "WACC above terminal growth"); put(K, f"B{r}", '=IF(Valuation!B7>Valuation!B8,"PASS","FAIL")', bold=True); status_cells.append(f"B{r}")
    r += 1
    put(K, f"A{r}", "Sensitivity centre = base value"); put(K, f"B{r}", '=IF(Valuation!I30="OK","PASS","FAIL")', bold=True); status_cells.append(f"B{r}")
    r += 2
    put(K, f"A{r}", "OVERALL", bold=True)
    overall = f"K!{r}"
    cnt = "+".join(f'COUNTIF({c},"FAIL")' for c in status_cells)
    put(K, f"B{r}", f'=IF(({cnt})=0,"ALL PASS","CHECK FAILURES")', bold=True, fill=YELLOW)
    overall_ref = f"Checks!B{r}"
    r += 2
    put(K, f"A{r}", "Extraction audit (agent, on PDF numbers)", bold=True, color=WHITE, fill=HEAD)
    for cc, h in zip("BCD", ["Year", "Result", "Detail"]):
        put(K, f"{cc}{r}", h, bold=True, color=WHITE, fill=HEAD)
    for chk, y, st, det in ctx["audit"]:
        r += 1
        put(K, f"A{r}", chk); put(K, f"B{r}", str(y)); put(K, f"C{r}", st, bold=True,
            color={"PASS": GREEN, "FAIL": "C00000"}.get(st, "7F7F7F")); put(K, f"D{r}", det, color="595959")
    setw(K, {"A": 44, **{col[y]: 11 for y in allyears}})

    # ---------------------------------------------------------- Extracted + log
    title(E, "Every line the agent read from the statement pages", "Category blank = not used (falls into a residual line). '(AI)' = labelled by the local LLM.")
    yrs_all = sorted({y for it in ctx["items"] for y in it["values"]})
    hdrs = ["Statement", "Page", "Section", "Label", "Category"] + [f"FY{y}" for y in yrs_all]
    for i, h in enumerate(hdrs):
        put(E, f"{L(1+i)}4", h, bold=True, color=WHITE, fill=HEAD)
    for k, it in enumerate(ctx["items"]):
        r = 5 + k
        for i, v in enumerate([it["stmt"], it["page"], it.get("section", ""), it["label"], it.get("category", "")]):
            put(E, f"{L(1+i)}{r}", v)
        for i, y in enumerate(yrs_all):
            if y in it["values"]:
                put(E, f"{L(6+i)}{r}", it["values"][y], NUM2, BLUE)
    setw(E, {"A": 10, "B": 6, "C": 28, "D": 52, "E": 22})
    E.freeze_panes = "A5"
    title(G, "Agent log", "What the agent did, step by step.")
    for i, s in enumerate(ctx["log"]):
        put(G, f"A{4+i}", s, color="404040")
    setw(G, {"A": 140})

    # ---------------------------------------------------------- Summary
    title(S, f"{ctx['company']} - 5-year financial model", f"Built by FinAgent from: {ctx['files']}  |  Unit: {unit}  |  {ctx.get('basis') or 'Basis not stated'} statements  |  {ctx['ai_line']}")
    put(S, "A5", "Scenario selector (1 = Base, 2 = Bull, 3 = Bear)", bold=True)
    put(S, "C5", 1, "0", BLUE, True, YELLOW)
    dv = DataValidation(type="list", formula1='"1,2,3"', allow_blank=False); S.add_data_validation(dv); dv.add("C5")
    put(S, "D5", "=Assumptions!D4", color=GREEN, bold=True)
    put(S, "A6", "Model checks", bold=True); put(S, "C6", f"={overall_ref}", color=GREEN, bold=True)
    put(S, "A8", "Key outputs (live, active scenario)", bold=True, color=WHITE, fill=HEAD)
    for cc in "BC":
        S[f"{cc}8"].fill = HEAD
    lf = fcols[-1]
    kos = [(f"Revenue FY{fyears[0]}E", f"=Model!{fcols[0]}{R['rev']}", NUM), (f"Revenue FY{fyears[-1]}E", f"=Model!{lf}{R['rev']}", NUM),
           (f"EBIT margin FY{fyears[-1]}E", f"=Model!{lf}{R['ebitm']}", PCT), (f"Net income FY{fyears[0]}E", f"=Model!{fcols[0]}{R['ni']}", NUM),
           (f"Unlevered FCF FY{fyears[-1]}E", f"=Valuation!F17", NUM), ("WACC", "=Valuation!B7", PCT),
           ("Enterprise value", "=Valuation!B25", NUM), ("Value per share", "=Valuation!B31", NUM2),
           ("Reference price", "=Valuation!B32", NUM2), ("Upside / (downside)", "=Valuation!B33", PCT),
           ("Terminal value % of EV", "=Valuation!B34", PCT)]
    for i, (lab, f, fmt) in enumerate(kos):
        put(S, f"A{9+i}", lab); put(S, f"C{9+i}", f, fmt, GREEN, lab == "Value per share")
    r = 9 + len(kos) + 1
    put(S, f"A{r}", "Scenario snapshot (values at build time; re-run or use the selector for live numbers)", bold=True, color=WHITE, fill=HEAD)
    for cc in "BCDE":
        S[f"{cc}{r}"].fill = HEAD
    for i, h in enumerate(["Base", "Bull", "Bear"]):
        put(S, f"{L(3+i)}{r+1}", h, bold=True, fill=SUB)
    snap = ctx["snapshot"]
    for j, (lab, key, fmt) in enumerate([(f"Revenue FY{fyears[-1]}E", "rev", NUM), (f"EBIT margin FY{fyears[-1]}E", "ebitm", PCT),
                                         (f"Unlevered FCF FY{fyears[-1]}E", "fcf", NUM), ("Value per share", "vps", NUM2)]):
        put(S, f"A{r+2+j}", lab)
        for i, sc in enumerate(["Base", "Bull", "Bear"]):
            v = snap.get(sc, {}).get(key)
            if v is not None:
                put(S, f"{L(3+i)}{r+2+j}", v, fmt, BLACK)
    r += 7
    put(S, f"A{r}", "AI summary", bold=True, color=WHITE, fill=HEAD)
    for cc in "BCDE":
        S[f"{cc}{r}"].fill = HEAD
    S.merge_cells(f"A{r+1}:E{r+12}")
    c = S[f"A{r+1}"]; c.value = ctx.get("memo") or "(Written by the AI in versions 2 and 3. In the Fast version, see the Dashboard and Insights tabs.)"
    c.alignment = Alignment(wrap_text=True, vertical="top"); c.font = font(size=10)
    setw(S, {"A": 46, "B": 4, "C": 14, "D": 14, "E": 14})

    if ctx.get("financial_co"):
        put(S, "A3", "WARNING: looks like a bank, NBFC or financial company. Do not use the forecast or valuation below.", bold=True, color="C00000")
    if ctx.get("insights"):
        put(S, "A7", "FinAgent health score (see Insights tab)", bold=True)
        put(S, "C7", ctx["insights"].get("score"), "0", bold=True)

    # charts (read Model rows)
    def cats_ref():
        return Reference(M, min_col=C0, max_col=C0 + len(allyears) - 1, min_row=4)

    ch = BarChart(); ch.title = f"Revenue ({unit}) - actual and estimate"; ch.y_axis.title = unit
    ch.add_data(Reference(M, min_col=1, max_col=C0 + len(allyears) - 1, min_row=R["rev"]), from_rows=True, titles_from_data=True)
    ch.set_categories(cats_ref()); ch.height, ch.width = 7, 16
    lc = LineChart(); lc.title = "Gross and EBIT margin"; lc.y_axis.number_format = "0%"
    for k in ("gm", "ebitm"):
        lc.add_data(Reference(M, min_col=1, max_col=C0 + len(allyears) - 1, min_row=R[k]), from_rows=True, titles_from_data=True)
    lc.set_categories(cats_ref()); lc.height, lc.width = 7, 16
    for sr in lc.series:
        sr.smooth = False
    fc = BarChart(); fc.title = f"Unlevered free cash flow ({unit})"
    fc.add_data(Reference(V, min_col=1, max_col=6, min_row=17), from_rows=True, titles_from_data=True)
    fc.set_categories(Reference(V, min_col=2, max_col=6, min_row=10)); fc.height, fc.width = 7, 16
    for chart in (ch, lc, fc):
        chart.roundedCorners = False
        chart.legend.position = "b"; chart.legend.overlay = False
        chart.x_axis.delete = False; chart.y_axis.delete = False
        if chart.title: chart.title.overlay = False
    S.add_chart(ch, "G4"); S.add_chart(lc, "G19"); S.add_chart(fc, "G34")

    if ctx.get("insights"):
        from insights import write_sheets
        write_sheets(wb, ctx, R, col, allyears, act, xr, C0)
    if ctx.get("india"):
        import ca_tools
        ca_tools.write_ratios(wb, ctx)
        ca_tools.write_cma(wb, ctx, R, col, allyears, act, xr, C0)
        ca_tools.write_planning(wb, ctx, act, xr, C0)
        order = ["Summary", "Insights", "Red_Flags", "SchIII_Ratios", "CMA_Data", "Audit_Planning", "Ratios", "Forensic", "Actuals",
                 "Assumptions", "Model", "Valuation", "Checks", "Extracted", "Audit_Log"]
        wb._sheets.sort(key=lambda s: order.index(s.title))
        ca_tools.indian_wording(wb)
    if ctx.get("advice"):
        import dashboard_sheet
        dashboard_sheet.write(wb, ctx, R, col, allyears, act, xr, C0)
        first = ["Dashboard", "Company_Ideas", "Predictions", "CA_Checklist"]
        wb._sheets.sort(key=lambda s: first.index(s.title) if s.title in first else 9)
        wb.active = 0
        for ws in wb.worksheets:
            ws.sheet_view.tabSelected = ws.title == "Dashboard"
    for ws in wb.worksheets:
        for row in ws.iter_rows():
            for c in row:
                if c.value is not None and (c.font is None or c.font.name != F):
                    c.font = Font(name=F, size=c.font.size or 10, bold=c.font.bold, color=c.font.color, italic=c.font.italic)
    wb.save(path)
    return R

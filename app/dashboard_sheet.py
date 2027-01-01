"""
dashboard_sheet.py - the first tab of the Excel file: figures, score, charts and links to every other tab.

Also writes two plain tabs: Company_Ideas and CA_Checklist. Figures on the Dashboard are live links.
"""
from openpyxl.chart import BarChart, BarChart3D, LineChart, Reference, Series
from openpyxl.chart.marker import DataPoint
from openpyxl.chart.shapes import GraphicalProperties
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter as L
from openpyxl.worksheet.pagebreak import Break

import settings
from view import ai_line

F = "Arial"
NAVY, INK, GREY, LINE = "10213D", "191919", "5D6066", "DADDE3"
S1, S2, S3, S4, S5 = "257DE0", "F47230", "00B894", "F2A600", "EE7FAC"
VCOL = {"fast": "A46F00", "local": "007D65", "cloud": "6A4CE2"}
fill = lambda c: PatternFill("solid", fgColor=c)
GOOD, WARN, BAD, PAPER = fill("D5F2D9"), fill("FFEFC2"), fill("FBD5D5"), fill("F6F7F9")
edge = Side(style="thin", color=LINE)
IND = '[>=10000000]##\\,##\\,##\\,##0;[>=100000]##\\,##\\,##0;##,##0'        # 1,78,650


def _t(ws, ref, v, size=10, bold=False, color=INK, fmt=None, wrap=False, bg=None, h="left", v_="center"):
    c = ws[ref]
    c.value = v
    c.font = Font(name=F, size=size, bold=bold, color=color)
    c.alignment = Alignment(horizontal=h, vertical=v_, wrap_text=wrap)
    if fmt: c.number_format = fmt
    if bg: c.fill = bg
    return c


def _style(ch, title, w, h, colors, fmt=None, legend=True):
    ch.title = title
    ch.width, ch.height = w, h
    ch.roundedCorners = False
    if legend:
        ch.legend.position = "b"; ch.legend.overlay = False
    else:
        ch.legend = None
    ch.title.overlay = False
    for ax in (ch.x_axis, ch.y_axis):
        ax.delete = False
    if fmt: ch.y_axis.number_format = fmt
    ch.y_axis.majorGridlines.spPr = GraphicalProperties(ln=None)
    ch.y_axis.majorGridlines.spPr.ln = __import__("openpyxl").drawing.line.LineProperties(solidFill="E7E7E7")
    for s, c in zip(ch.series, colors):
        s.graphicalProperties.solidFill = c
        s.graphicalProperties.line.solidFill = c


def write(wb, ctx, R, col, allyears, act, xr, C0):
    d, ins, adv = ctx["data"], ctx["insights"], ctx["advice"]
    ws = wb.create_sheet("Dashboard", 0)
    ws.sheet_view.showGridLines = False
    ws.sheet_view.zoomScale = 90
    ws.sheet_properties.tabColor = NAVY
    for i in range(1, 15):
        ws.column_dimensions[L(i)].width = 2 if i in (1, 14) else 13.5
    ver = settings.VERSIONS[ctx["version"]]
    for r in (1, 2, 3):
        for i in range(1, 15):
            ws[f"{L(i)}{r}"].fill = fill(NAVY)
    ws.row_dimensions[1].height = 30
    _t(ws, "B1", ctx["company"], 20, True, "FFFFFF", bg=fill(NAVY))
    _t(ws, "B2", f"FY{act[-1]} at a glance. Amounts in {ctx['unit']}. {(ctx['basis'] or 'Basis not stated').capitalize()} accounts.", 10, False, "B9C6DC", bg=fill(NAVY))
    _t(ws, "B3", ai_line(ctx), 10, True, "FFFFFF", bg=fill(NAVY))
    for i in range(1, 15):
        ws[f"{L(i)}4"].fill = fill(VCOL[ctx["version"]])
    ws.row_dimensions[4].height = 5

    # ------------------------------------------------ tiles: live links
    t, p = act[-1], act[-2] if len(act) > 1 else None
    has = lambda k, y: d.get(k, {}).get(y) is not None
    cell = lambda k, y: f"Actuals!{L(C0 + act.index(y))}{xr[k]}"
    big = max([abs(x) for x in d.get("revenue", {}).values()], default=0) >= 10000
    nf = IND if ctx["india"] and big else ("#,##0" if big else "#,##0.00;-#,##0.00")
    axf = IND if ctx["india"] and big else "#,##0"
    tiles = [("Sales", "revenue"), ("Operating profit", "ebit"), ("Profit after tax", "net_income"), ("Cash from operations", "cfo"), ("Net worth", "equity"), ("Total borrowings", "debt")]
    for i, (name, k) in enumerate(tiles):
        c1, c2 = L(2 + 2 * i), L(3 + 2 * i)
        for r in (6, 7, 8):
            for cc in (c1, c2):
                ws[f"{cc}{r}"].fill = PAPER
                ws[f"{cc}{r}"].border = Border(top=edge if r == 6 else None, bottom=edge if r == 8 else None, left=edge if cc == c1 else None, right=edge if cc == c2 else None)
            ws.merge_cells(f"{c1}{r}:{c2}{r}")
        _t(ws, f"{c1}6", "  " + name, 10, False, GREY, bg=PAPER)
        _t(ws, f"{c1}7", f"={cell(k, t)}" if has(k, t) else "not shown", 17, True, INK, nf, bg=PAPER).alignment = Alignment(horizontal="left", vertical="center", indent=1)
        if p and has(k, t) and has(k, p) and d[k][p] > 0:
            ws[f"{c1}8"] = f"={cell(k, t)}/{cell(k, p)}-1"
            good = k != "debt"
            up, dn = ("006C10", "B02425") if good else ("B02425", "006C10")
            ws[f"{c1}8"].number_format = f'"\u25b2 "0.0%" vs FY{p}";"\u25bc "0.0%" vs FY{p}";"no change"'
            ws[f"{c1}8"].font = Font(name=F, size=10, bold=True, color=up if d[k][t] >= d[k][p] else dn)
            ws[f"{c1}8"].alignment = Alignment(horizontal="left", indent=1)
    ws.row_dimensions[7].height = 28

    # ------------------------------------------------ score, signals, first things to read
    _t(ws, "B10", "Financial health", 12, True)
    ws.merge_cells("B11:C14")
    sc = ins["score"]
    _t(ws, "B11", sc if sc is not None else "Not scored", 36 if sc is not None else 12, True, INK, "0", bg=GOOD if (sc or 0) >= 70 else WARN if (sc or 0) >= 45 else BAD, h="center")
    _t(ws, "B15", "out of 100. A screening aid,", 9, False, GREY)
    _t(ws, "B16", "not a credit rating.", 9, False, GREY)
    _t(ws, "E10", "Signals", 12, True)
    for i, (area, light, text, _w) in enumerate(ins["lights"][:9]):
        r = 11 + i
        _t(ws, f"E{r}", {"G": "Good", "A": "Watch", "R": "Concern"}[light], 9, True, INK, bg={"G": GOOD, "A": WARN, "R": BAD}[light], h="center")
        _t(ws, f"F{r}", f"{area.split(' (')[0]}: {text}", 10)
    r0 = 12 + max(len(ins["lights"][:9]), 6)
    _t(ws, f"B{r0}", "Read this first", 12, True)
    todo = [f"Serious warning: {f['meaning']} (page {f['pages'][0]})." for f in ctx["flags"] if f["severity"] == "HIGH"][:3]
    todo += [f"A figure may be misread: {a} failed for FY{y}. Compare with the PDF." for a, y, s, _x in ctx["audit"] if s == "FAIL"][:2]
    todo += [f"{i['title']}. {i['text']}" for i in adv["ideas"] if i["kind"] == "watch"][:4]
    for i, x in enumerate((todo or ["Nothing urgent was found. See Company_Ideas for improvements."])[:5]):
        r = r0 + 1 + i
        ws.merge_cells(f"B{r}:M{r}")
        _t(ws, f"B{r}", "\u2022 " + x, 10, wrap=True)
        ws.row_dimensions[r].height = 15 * (1 + len(x) // 150)
    if ctx.get("memo"):
        r = r0 + 6
        ws.merge_cells(f"B{r}:M{r}")
        _t(ws, f"B{r}", "AI summary (check before sharing): " + ctx["memo"], 10, wrap=True, color=GREY)
        ws.row_dimensions[r].height = 15 * (1 + len(ctx["memo"]) // 140)

    # ------------------------------------------------ links
    r = r0 + (8 if ctx.get("memo") else 2 + min(max(len(todo), 1), 5))
    _t(ws, f"B{r}", "Go to", 12, True)
    links = [("Company_Ideas", "Ideas for the company"), ("Predictions", "Predictions"), ("CA_Checklist", "Questions and legal limits"), ("Red_Flags", "Warning signs"), ("SchIII_Ratios", "Schedule III ratios"), ("CMA_Data", "CMA data for banks"), ("Audit_Planning", "Audit planning"),
             ("Ratios", "All ratios"), ("Forensic", "Forensic scores"), ("Actuals", "Reported figures"), ("Model", "5-year forecast"), ("Assumptions", "Change assumptions"), ("Valuation", "Valuation"), ("How_Calculated", "How it is calculated")]
    links = [x for x in links if x[0] in wb.sheetnames or x[0] in ("Company_Ideas", "CA_Checklist", "Predictions", "How_Calculated")]
    for i, (sheet, label) in enumerate(links):
        rr, cc = r + 1 + i // 6, L(2 + 2 * (i % 6))
        ws.merge_cells(f"{cc}{rr}:{L(3 + 2 * (i % 6))}{rr}")
        c = _t(ws, f"{cc}{rr}", label, 10, True, "1B64BE", bg=fill("EAF2FD"), h="center")
        c.hyperlink = f"#'{sheet}'!A1"
        c.font = Font(name=F, size=10, bold=True, color="1B64BE", underline="single")
        c.border = Border(left=edge, right=edge, top=edge, bottom=edge)
        ws.row_dimensions[rr].height = 20

    # ------------------------------------------------ figures behind the charts (also on this tab, at the bottom)
    top = r + 4
    base = top + 78
    _t(ws, f"B{base}", "Figures behind the charts", 12, True)
    years = allyears if not ctx["financial_co"] else act
    _t(ws, f"B{base + 1}", ctx["unit"], 9, True, GREY)
    for i, y in enumerate(years):
        _t(ws, f"{L(4 + i)}{base + 1}", f"FY{y}{'' if y in act else ' est.'}", 9, True, GREY, h="right")
    M = lambda k, y: f"=Model!{col[y]}{R[k]}"
    rows = [("Sales", lambda y: M("rev", y)), ("Operating profit", lambda y: M("ebit", y)), ("Profit after tax", lambda y: M("ni", y)),
            ("Cash from operations", lambda y: M("cfo", y) if y not in act or has("cfo", y) else None)]
    rowno = {}
    def put_row(off, name, fn, ys, fmt=nf):
        rowno[name] = base + off
        _t(ws, f"B{base + off}", name, 9)
        for i, y in enumerate(ys):
            v = fn(y)
            if v is not None:
                _t(ws, f"{L(4 + i)}{base + off}", v, 9, False, INK, fmt, h="right")
    for i, (n, fn) in enumerate(rows):
        put_row(2 + i, n, fn, years)
    for i, (n, k) in enumerate((("Gross margin", "gp"), ("Operating margin", "ebit"), ("Net margin", "ni"))):
        put_row(6 + i, n, lambda y, k=k: f"=IF(Model!{col[y]}{R['rev']}=0,0,Model!{col[y]}{R[k]}/Model!{col[y]}{R['rev']})", years, "0.0%")
    bs = [y for y in act if has("total_assets", y)]
    b2 = base + 11
    for i, y in enumerate(bs):
        _t(ws, f"{L(4 + i)}{b2}", f"FY{y}", 9, True, GREY, h="right")
    A = lambda k, y: cell(k, y) if has(k, y) else "0"
    own = [("Cash and short-term investments", lambda y: f"={A('cash', y)}+{A('securities', y)}"), ("Trade receivables", lambda y: f"={A('receivables', y)}"), ("Inventories", lambda y: f"={A('inventory', y)}"),
           ("Property, plant and equipment", lambda y: f"={A('ppe', y)}"), ("Other assets", lambda y: f"=MAX(0,{A('total_assets', y)}-{A('cash', y)}-{A('securities', y)}-{A('receivables', y)}-{A('inventory', y)}-{A('ppe', y)})")]
    owe = [("Net worth", lambda y: f"={A('equity', y)}"), ("Borrowings", lambda y: f"={A('debt', y)}"), ("Trade payables", lambda y: f"={A('payables', y)}"),
           ("Other dues", lambda y: f"=MAX(0,{A('total_assets', y)}-{A('equity', y)}-{A('debt', y)}-{A('payables', y)})")]
    for i, (n, fn) in enumerate(own + owe):
        put_row(12 + i, n, fn, bs)

    if not ctx["financial_co"]:
        fy5 = [y for y in allyears if y not in act]
        for i, y in enumerate(fy5):
            _t(ws, f"{L(4 + i)}{base + 22}", f"FY{y} est.", 9, True, GREY, h="right")
        for i, (nm, k) in enumerate((("Good case", "Bull"), ("Base case", "Base"), ("Weak case", "Bear"))):
            put_row(23 + i, nm, lambda y, k=k: ctx["snapshot"][k]["rows"][fy5.index(y)]["ni"], fy5)

    def series(ch, names, n, hdr):
        for nm in names:
            s = Series(Reference(ws, min_col=4, max_col=3 + n, min_row=rowno[nm]), title=nm)
            ch.series.append(s)
        ch.set_categories(Reference(ws, min_col=4, max_col=3 + n, min_row=hdr))
        return ch

    def tint(ch, colors):                              # estimates are drawn lighter than reported years
        for s, c in zip(ch.series, colors):
            light = "".join(f"{round(int(c[i:i + 2], 16) * 0.45 + 255 * 0.55):02X}" for i in (0, 2, 4))
            for i in range(len(act), n):
                pt = DataPoint(idx=i); pt.graphicalProperties.solidFill = light; pt.graphicalProperties.line.solidFill = light
                s.dPt.append(pt)

    half, hh = 15.5, 8.6
    n = len(years)
    a = series(BarChart(), ["Sales"], n, base + 1); a.gapWidth = 60
    _style(a, "Sales (estimates from the base case)", half, hh, [S1], axf, False)
    b = series(BarChart(), ["Operating profit", "Profit after tax", "Cash from operations"], n, base + 1); b.gapWidth = 60; b.overlap = -5
    _style(b, "Profit and cash", half, hh, [S2, S3, S4], axf)
    tint(a, [S1]); tint(b, [S2, S3, S4])
    c3 = BarChart3D(); c3.type = "col"; c3.grouping = "standard"
    series(c3, ["Cash from operations", "Profit after tax", "Operating profit"], n, base + 1); c3.gapWidth = 60
    _style(c3, "3D view: cash, profit after tax and operating profit", half * 2 + 0.3, 11, [S4, S3, S2], axf)
    tint(c3, [S4, S3, S2])
    c3.view3D.rotX, c3.view3D.rotY, c3.view3D.rAngAx = 18, 28, False
    if c3.z_axis is not None:
        c3.z_axis.delete = True
    m = series(LineChart(), ["Gross margin", "Operating margin", "Net margin"], n, base + 1)
    _style(m, "Margins", half, hh, [S1, S2, S3], "0%")
    for s in m.series:
        s.smooth = False; s.graphicalProperties.line.width = 24000
    o = BarChart(); o.type = "bar"; o.grouping = "stacked"; o.overlap = 100; o.gapWidth = 50
    series(o, [x[0] for x in own], len(bs), b2); _style(o, "What it owns", half, hh, [S1, S2, S3, S4, S5], axf)
    w = BarChart(); w.type = "bar"; w.grouping = "stacked"; w.overlap = 100; w.gapWidth = 50
    series(w, [x[0] for x in owe], len(bs), b2); _style(w, "Who paid for it", half, hh, [S1, S2, S3, S4], axf)
    for ch, at in ((a, f"B{top}"), (b, f"H{top}"), (c3, f"B{top + 18}"), (o, f"B{top + 41}"), (w, f"H{top + 41}")):
        ws.add_chart(ch, at)
    ws.add_chart(m, f"B{top + 59}")
    if not ctx["financial_co"]:
        q = series(LineChart(), ["Good case", "Base case", "Weak case"], 5, base + 22)
        _style(q, "Profit after tax in three cases", half, hh, [S3, S1, S2], axf)
        for s in q.series:
            s.smooth = False; s.graphicalProperties.line.width = 24000
        ws.add_chart(q, f"H{top + 59}")
    ws.row_breaks.append(Break(id=top + 40)); ws.row_breaks.append(Break(id=base - 1))
    ws.page_setup.orientation = "portrait"; ws.page_setup.fitToWidth = 1; ws.page_setup.fitToHeight = 0
    ws.sheet_properties.pageSetUpPr = __import__("openpyxl").worksheet.properties.PageSetupProperties(fitToPage=True)
    _ideas(wb, ctx)
    _checklist(wb, ctx)
    _predictions(wb, ctx)
    _method(wb, ctx)


def _table(ws, r, heads, rows, widths):
    for i, (h, w) in enumerate(zip(heads, widths)):
        _t(ws, f"{L(1 + i)}{r}", h, 10, True, "FFFFFF", bg=fill(NAVY))
        ws.column_dimensions[L(1 + i)].width = max(w, ws.column_dimensions[L(1 + i)].width if r > 4 else 0)
    for j, row in enumerate(rows):
        for i, v in enumerate(row):
            c = _t(ws, f"{L(1 + i)}{r + 1 + j}", v, 10, i == 0, wrap=True, v_="top")
            c.border = Border(bottom=edge)
            if isinstance(v, float): c.number_format = "#,##0.00"
        ws.row_dimensions[r + 1 + j].height = 14 * max(1, max(1 + int(len(str(v or "")) * 1.15) // int(w) for v, w in zip(row, widths)))
    return r + 1 + len(rows)


def _head(ws, title, sub):
    ws.sheet_view.showGridLines = False
    _t(ws, "A1", title, 14, True, NAVY); _t(ws, "A2", sub, 9, False, GREY)


def _ideas(wb, ctx):
    ws = wb.create_sheet("Company_Ideas"); ws.sheet_properties.tabColor = "00B894"
    _head(ws, "Ideas for the company", f"What each step is worth, worked out from the reported figures. Amounts in {ctx['unit']}.")
    rows = [(i["title"], abs(round(float(i["amount"]), 2)) if i["amount"] is not None else "", i["text"], i["how"], {"watch": "Needs attention", "good": "Strength", "option": "Option"}[i["kind"]]) for i in ctx["advice"]["ideas"]]
    _table(ws, 4, ["Idea", "Worth", "What we see", "Do this", "Type"], rows or [("No ideas: not enough figures, or a financial company.", "", "", "", "")], [34, 16, 70, 56, 16])
    ws.freeze_panes = "A5"


def _checklist(wb, ctx):
    ws = wb.create_sheet("CA_Checklist"); ws.sheet_properties.tabColor = "7030A0"
    adv = ctx["advice"]
    _head(ws, "CA checklist: questions for the client and legal size limits", "Use Status and Remarks as your working paper.")
    r = _table(ws, 4, ["Area", "Question for the client", "Ask for", "Why it matters", "Status", "Remarks"],
               [(q["area"], q["q"], q["doc"], q["why"], "Open", "") for q in adv["questions"]] or [("", "No questions came up from the figures.", "", "", "", "")], [28, 60, 46, 46, 14, 36])
    if adv["limits"]:
        _t(ws, f"A{r + 1}", "Legal size limits", 12, True)
        note = "Checked on the " + (ctx["basis"] or "reported") + " figures. " + ("Most limits are tested on standalone accounts, so confirm there. " if ctx["basis"] == "consolidated" else "")
        _t(ws, f"A{r + 2}", note + f"Limits as of {adv['limits_date']}; confirm the current law.", 9, False, GREY)
        e = _table(ws, r + 3, ["Rule", "Limit", "This company", "Note", "Result", "Law"], [(x["rule"], x["limit"], x["figure"], x["note"], x["result"], x["law"]) for x in adv["limits"]], [28, 60, 46, 46, 14, 36])
        for rr in range(r + 4, e):
            ws[f"E{rr}"].fill = {"Applies": fill("D6E6FB"), "Check": WARN}.get(ws[f"E{rr}"].value, PAPER)
    ws.freeze_panes = "A5"


def _predictions(wb, ctx):
    """Ranges, chances, comparison with other companies and new wording. Plain values: they come from past companies, not from this model."""
    p = ctx.get("pred")
    ws = wb.create_sheet("Predictions"); ws.sheet_properties.tabColor = "2A78D6"
    _head(ws, "Predictions", "What happened next to companies with similar figures. Useful hints, not certainty. They do not know the news, the orders or the law.")
    W, pc, r = [44, 18, 18, 18, 18, 18, 60], "0.0%", 4
    fy = ctx["actual_years"][-1]
    rng = p and p.get("range")
    if not rng:
        _t(ws, "A4", "No prediction for this report. " + ((p or {}).get("why_not") or "")); ws.column_dimensions["A"].width = 44
    else:
        heads = ["Low (10 of 100 below)", "25 of 100 below", "Middle", "75 of 100 below", "High (90 of 100 below)"]
        _t(ws, f"A{r}", f"Likely range, in {ctx['unit']}", 12, True)
        rows = [(f"Sales FY{fy + 1 + i}", *map(float, b)) for i, b in enumerate(rng["sales"])] + [(f"Operating profit FY{fy + 1}", *map(float, rng["profit"])), (f"Sales growth FY{fy + 1}", *map(float, rng["growth"]))]
        e = _table(ws, r + 1, [""] + heads, rows, W[:6])
        for c in ws[f"B{e - 1}:F{e - 1}"][0]: c.number_format = pc
        for row in ws[f"B{r + 2}:F{e - 2}"]:
            for c in row: c.number_format = "#,##0"
        _t(ws, f"A{e}", "In tests on later years, real sales fell between Low and High in about 80 of 100 cases, and real operating profit in 75 to 80.", 9, False, GREY)
        r = e + 2
        if p["risks"]:
            _t(ws, f"A{r}", f"Chances for FY{fy + 1}", 12, True)
            say = {"high": "Higher than usual", "usual": "About usual", "low": "Lower than usual"}
            e = _table(ws, r + 1, ["What could happen", "This company", "Average company", "Level", "Test score, US", "Test score, India", "Why"],
                       [(k["label"], float(k["p"]), float(k["usual"]), say[k["level"]], float(k["auc_us"]), float(k["auc_india"]) if k["auc_india"] is not None else "", ". ".join(x for x in ("Raises it: " + ", ".join(k["up"]) if k["up"] else "", "Lowers it: " + ", ".join(k["down"]) if k["down"] else "") if x)) for k in p["risks"]], W)
            for rr in range(r + 2, e):
                ws[f"B{rr}"].number_format = ws[f"C{rr}"].number_format = "0%"
                ws[f"D{rr}"].fill = {"Higher than usual": BAD, "Lower than usual": GOOD}.get(ws[f"D{rr}"].value, PAPER)
            _t(ws, f"A{e}", "Test score: 0.50 is a guess and 1.00 is a perfect ranking.", 9, False, GREY)
            r = e + 2
    peers = p and p.get("peers")
    if peers:
        tb = peers["tables"][peers["sector"]]
        _t(ws, f"A{r}", f"Against other companies: {peers['sector']}, {tb['n']} large listed Indian companies", 12, True)
        e = _table(ws, r + 1, ["Ratio", "This company", "Lowest quarter ends at", "Middle", "Highest quarter starts at", "Higher than, of 100"], [(x["label"], float(x["v"]), float(x["q"][2]), float(x["q"][3]), float(x["q"][4]), int(x["at"])) for x in tb["rows"]], W[:6])
        for x, rr in zip(tb["rows"], range(r + 2, e)):
            for c in ws[f"B{rr}:E{rr}"][0]: c.number_format = {"pct": pc, "pts": pc, "days": "0"}.get(x["kind"], "0.00")
        r = e + 1
    if ctx.get("changes"):
        _t(ws, f"A{r}", "New in this year's wording", 12, True)
        _t(ws, f"A{r + 1}", "Statements that last year's report did not have", 9, False, GREY)
        for i, x in enumerate(ctx["changes"]):
            rr = r + 2 + i
            _t(ws, f"A{rr}", f"{x['topic']} (page {', '.join(map(str, x['pages'][:3]))})", 10, True, v_="top")
            ws.merge_cells(f"B{rr}:G{rr}"); _t(ws, f"B{rr}", x["text"], 10, wrap=True, v_="top")
            ws.row_dimensions[rr].height = 15 * (1 + len(x["text"]) // 130)
    ws.freeze_panes = "A4"


def _method(wb, ctx):
    """The list of explanations of the web page, as a table."""
    import view
    ws = wb.create_sheet("How_Calculated"); ws.sheet_properties.tabColor = "8A8A8A"
    _head(ws, "How everything is calculated", f"Every method, with this company's own numbers. Amounts in {ctx['unit']}.")
    _table(ws, 4, ["Area", "Figure or chart", "How it is calculated", "This company"], [(e["area"], e["title"], e["how"], e["example"]) for e in view.collect(ctx)["explain"]], [22, 34, 90, 62])
    ws.freeze_panes = "C5"

"""
insights.py - turns extracted numbers + red-flag scan into analyst insights.

compute()        -> forensic scores (Altman Z'', Piotroski F, Beneish M, accruals), health lights,
                    plain-English "top insights"  (pure python, used by the memo too)
write_sheets()   -> Insights dashboard, Ratios (live formulas), Forensic, Red_Flags sheets
These are screening tools, not ratings: every number links back to a page in the report.
"""
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter as L

F = "Arial"
GREEN_F, AMBER_F, RED_F, GREY_F = (PatternFill("solid", fgColor=c) for c in ("C6EFCE", "FFEB9C", "FFC7CE", "EDEDED"))
HEAD = PatternFill("solid", fgColor="1F3864")
SUB = PatternFill("solid", fgColor="D9E1F2")
NUM = '#,##0;(#,##0);"-"'
PCT = '0.0%;(0.0%);"-"'
X = '0.00"x";(0.00"x");"-"'
D1 = '0.0;(0.0);"-"'


def _g(d, k, y):
    v = d.get(k, {}).get(y)
    return v


def _div(a, b):
    return a / b if a is not None and b not in (None, 0) else None


# =================================================================== compute
def compute(d, act, flags, unit):
    ys = act
    t, tp = ys[-1], (ys[-2] if len(ys) > 1 else None)
    g = lambda k, y=t: _g(d, k, y)
    res = {"lights": [], "bullets": [], "forensic": {}, "unit": unit}

    def cur_assets(y):
        v = g("total_current_assets", y)
        if v is not None:
            return v, False
        parts = [g(k, y) for k in ("cash", "securities", "receivables", "inventory")]
        return (sum(p or 0 for p in parts), True) if any(p is not None for p in parts) else (None, True)

    def cur_liab(y):
        v = g("total_current_liabilities", y)
        if v is not None:
            return v, False
        parts = [g("payables", y), g("st_debt", y)]
        return (sum(p or 0 for p in parts), True) if any(p is not None for p in parts) else (None, True)

    # ---------------- Altman Z'' (emerging-market / non-manufacturer version)
    altman = {}
    for y in ys:
        ta, tl, eq = g("total_assets", y), g("total_liabilities", y), g("equity", y)
        if not ta or tl is None or eq is None:
            continue
        ca, a1 = cur_assets(y); cl, a2 = cur_liab(y)
        re_ = g("retained_earnings", y)
        x1 = _div((ca or 0) - (cl or 0), ta)
        x2 = _div(re_ if re_ is not None else eq, ta)
        x3 = _div(g("ebit", y), ta)
        x4 = _div(eq, tl) if tl else 5.0
        if None in (x1, x2, x3):
            continue
        z = 6.56 * x1 + 3.26 * x2 + 6.72 * x3 + 1.05 * min(x4, 10)
        zone = "Safe" if z > 2.6 else ("Grey" if z >= 1.1 else "Distress")
        altman[y] = {"z": z, "zone": zone, "x": (x1, x2, x3, x4), "approx": a1 or a2 or re_ is None}
    res["forensic"]["altman"] = altman

    # ---------------- Piotroski F-score (needs two balance sheets)
    pio = None
    if tp and g("total_assets") and g("total_assets", tp):
        roa = lambda y: _div(g("net_income", y), g("total_assets", y))
        cr = lambda y: _div(cur_assets(y)[0], cur_liab(y)[0])
        ltd = lambda y: _div((g("debt", y) or 0) - (g("st_debt", y) or 0), g("total_assets", y))
        gm = lambda y: _div(g("gross_profit", y), g("revenue", y))
        at = lambda y: _div(g("revenue", y), g("total_assets", y))
        sh = lambda y: g("shares_diluted", y) or g("shares_basic", y)

        def test(name, a, b, op):
            if a is None or (b is None and op != "pos"):
                return (name, None)
            ops = {"pos": lambda: a > 0, "gt": lambda: a > b, "lt": lambda: a < b, "le": lambda: a <= b}
            ok = ops[op]()
            return (name, bool(ok))

        tests = [test("Return on assets > 0", roa(t), None, "pos"),
                 test("Cash from operations > 0", g("cfo"), None, "pos"),
                 test("ROA improved", roa(t), roa(tp), "gt"),
                 test("Cash from operations > net income (quality)", g("cfo"), g("net_income"), "gt"),
                 test("Long-term debt / assets fell", ltd(t), ltd(tp), "lt" if ltd(t) else "le"),
                 test("Current ratio improved", cr(t), cr(tp), "gt"),
                 test("No share dilution", sh(t), sh(tp), "le"),
                 test("Gross margin improved", gm(t), gm(tp), "gt"),
                 test("Asset turnover improved", at(t), at(tp), "gt")]
        avail = [x for x in tests if x[1] is not None]
        pio = {"score": sum(1 for x in avail if x[1]), "of": len(avail), "tests": tests, "year": t}
    res["forensic"]["piotroski"] = pio

    # ---------------- Beneish M-score (8 variables)
    ben = None
    if tp and g("revenue") and g("revenue", tp) and g("total_assets") and g("total_assets", tp):
        def r(a, b, default=1.0):
            return a / b if a is not None and b not in (None, 0) else default
        S, Sp = g("revenue"), g("revenue", tp)
        dsri = r(_div(g("receivables"), S), _div(g("receivables", tp), Sp))
        gmi = r(_div(g("gross_profit", tp), Sp), _div(g("gross_profit"), S))
        aq = lambda y: 1 - ((cur_assets(y)[0] or 0) + (g("ppe", y) or 0)) / g("total_assets", y)
        aqi = r(aq(t), aq(tp)) if aq(tp) > 0.001 else 1.0
        sgi = S / Sp
        dep = lambda y: _div(g("da", y), (g("da", y) or 0) + (g("ppe", y) or 0))
        depi = r(dep(tp), dep(t))
        sgai = r(_div(g("sga"), S), _div(g("sga", tp), Sp))
        lv = lambda y: _div(g("total_liabilities", y), g("total_assets", y))
        lvgi = r(lv(t), lv(tp))
        tata = _div((g("net_income") or 0) - (g("cfo") or 0), g("total_assets")) if g("cfo") is not None else 0.0
        m = (-4.84 + 0.920 * dsri + 0.528 * gmi + 0.404 * aqi + 0.892 * sgi + 0.115 * depi
             - 0.172 * sgai + 4.679 * tata - 0.327 * lvgi)
        ben = {"m": m, "year": t, "parts": [("DSRI receivables vs sales", dsri), ("GMI gross margin decline", gmi),
                                            ("AQI asset quality", aqi), ("SGI sales growth", sgi),
                                            ("DEPI depreciation slowdown", depi), ("SGAI SG&A vs sales", sgai),
                                            ("LVGI leverage", lvgi), ("TATA accruals / assets", tata)],
               "flag": m > -1.78}
    res["forensic"]["beneish"] = ben

    # ---------------- cash quality, accruals
    yrs_cf = [y for y in ys if g("cfo", y) is not None and g("net_income", y) is not None]
    cum_cfo = sum(g("cfo", y) for y in yrs_cf); cum_ni = sum(g("net_income", y) for y in yrs_cf)
    cconv = _div(cum_cfo, cum_ni) if cum_ni and cum_ni > 0 else None
    res["forensic"]["cash_conversion"] = (cconv, yrs_cf)
    sloan = _div((g("net_income") or 0) - (g("cfo") or 0), g("total_assets")) if g("cfo") is not None else None
    res["forensic"]["sloan"] = sloan

    # ---------------- health lights  (area, light, metric text, why)
    L_ = res["lights"]
    rv = [(y, g("revenue", y)) for y in ys if g("revenue", y)]
    if len(rv) >= 2:
        n = rv[-1][0] - rv[0][0]
        cagr = (rv[-1][1] / rv[0][1]) ** (1 / n) - 1 if n > 0 and rv[0][1] > 0 else None
        if cagr is not None:
            L_.append(("Growth", "G" if cagr > 0.10 else ("A" if cagr > 0.0 else "R"),
                       f"Sales grew {cagr:.1%} a year on average, FY{rv[0][0]} to FY{rv[-1][0]}", "Above 10% is strong. Below zero means it is shrinking"))
    em = [(y, _div(g("ebit", y), g("revenue", y))) for y in ys if _div(g("ebit", y), g("revenue", y)) is not None]
    if em:
        last, first = em[-1][1], em[0][1]
        L_.append(("Profitability", "G" if last > 0.15 and last >= first - 0.02 else ("A" if last > 0.05 else "R"),
                   f"Operating margin is {last:.1%} (it was {first:.1%} in FY{em[0][0]})", "Level and direction of operating margin"))
    if cconv is not None:
        L_.append(("Cash quality", "G" if cconv >= 0.9 else ("A" if cconv >= 0.7 else "R"),
                   f"Cash from operations was {cconv:.0%} of profit over {len(yrs_cf)} years",
                   "Below 70% means profits are not turning into cash"))
    if tp and g("receivables") and g("receivables", tp) and g("revenue", tp):
        arg = g("receivables") / g("receivables", tp) - 1; sg = g("revenue") / g("revenue", tp) - 1
        gap = arg - sg
        L_.append(("Working capital", "G" if gap <= 0.05 else ("A" if gap <= 0.15 else "R"),
                   f"Receivables changed by {arg:+.0%} and sales by {sg:+.0%} in FY{t}",
                   "Receivables that grow faster than sales can mean sales were booked early"))
    ebitda = (g("ebit") or 0) + (g("da") or 0)
    if g("debt") is not None and ebitda:
        nd = (g("debt") or 0) - (g("cash") or 0) - (g("securities") or 0)
        nde = nd / ebitda
        ic = _div(g("ebit"), g("interest_expense"))
        L_.append(("Leverage", "G" if nd <= 0 or 0 <= nde < 1 else ("A" if 0 <= nde < 3 else "R"),
                   (f"Net debt is {nde:.1f} times EBITDA" if nd > 0 and ebitda > 0 else "Cash is larger than all loans" if nd <= 0 else "There is debt but no operating profit to service it") + (f"; operating profit covers interest {ic:.1f} times" if ic else ""),
                   "Banks become careful above 3 times"))
    if altman:
        a = altman[max(altman)]
        L_.append(("Distress (Altman Z'')", {"Safe": "G", "Grey": "A", "Distress": "R"}[a["zone"]],
                   f"Z'' is {a['z']:.2f}, in the {a['zone'].lower()} zone" + (" (some inputs estimated)" if a["approx"] else ""),
                   "Above 2.6 is safe. Below 1.1 is a sign of distress"))
    if ben:
        L_.append(("Earnings manipulation (Beneish M)", "R" if ben["flag"] else "G",
                   f"M-score is {ben['m']:.2f}; the warning line is -1.78", "Above the line looks like past manipulators. Very fast growth can also cause it"))
    if pio:
        s = pio["score"]; o = pio["of"]
        L_.append(("Fundamental trend (Piotroski F)", "G" if s >= 0.7 * o else ("A" if s >= 0.45 * o else "R"),
                   f"{s} of {o} tests passed", "8 or 9 is strong, 3 or less is weak"))
    high = [f for f in flags if f["severity"] == "HIGH"]
    med = [f for f in flags if f["severity"] == "MEDIUM"]
    L_.append(("Governance & audit (full-report scan)", "R" if high else ("A" if med else "G"),
               f"{len(high)} high and {len(med)} medium warning signs",
               "Each one has its page number and sentence"))

    # ---------------- top insights in plain English
    B = res["bullets"]
    if len(rv) >= 2:
        B.append(f"Revenue went from {rv[0][1]:,.0f} to {rv[-1][1]:,.0f} {unit} between FY{rv[0][0]} and FY{rv[-1][0]}.")
    gms = [(y, _div(g("gross_profit", y), g("revenue", y))) for y in ys if _div(g("gross_profit", y), g("revenue", y))]
    if len(gms) >= 2:
        ch = gms[-1][1] - gms[-2][1]
        B.append(f"Gross margin {'expanded' if ch > 0 else 'contracted'} by {abs(ch) * 100:.1f} pts to {gms[-1][1]:.1%} in FY{gms[-1][0]}"
                 + (" - pricing power or mix is improving." if ch > 0 else " - watch input costs / pricing."))
    if cconv is not None:
        B.append(f"Over {len(yrs_cf)} years the company turned {cconv:.0%} of reported profit into operating cash"
                 + (" - earnings look cash-backed." if cconv >= 0.9 else " - a gap worth investigating (working capital, other income, accruals)."))
    if tp and g("inventory") and g("inventory", tp) and g("cogs") and g("cogs", tp):
        dio_t = g("inventory") / g("cogs") * 365; dio_p = g("inventory", tp) / g("cogs", tp) * 365
        if abs(dio_t - dio_p) > 10:
            B.append(f"Inventory days moved from {dio_p:.0f} to {dio_t:.0f}" +
                     (" - stock is building up faster than sales (demand or obsolescence risk)." if dio_t > dio_p else " - inventory is being run tighter."))
    if g("exceptional"):
        B.append(f"One-off (exceptional) items changed profit before tax by {g('exceptional'):+,.0f} {unit} in FY{t}. Leave them out when you compare years.")
    if g("other_income") is not None and g("pretax"):
        oi = (g("other_income") or 0) + (g("interest_income") or 0)
        share = oi / g("pretax") if g("pretax") else 0
        if share > 0.15:
            B.append(f"Other / non-operating income is {share:.0%} of pre-tax profit in FY{t} - core business is weaker than headline profit.")
    if g("pretax") and g("tax") is not None:
        etr = g("tax") / g("pretax")
        if etr < 0.12 or etr > 0.40:
            B.append(f"Effective tax rate is unusual at {etr:.0%} in FY{t} - check one-offs or incentives in the tax note.")
    if g("capex") and g("da"):
        cd = g("capex") / g("da")
        B.append(f"Capex is {cd:.1f}x depreciation" + (" - the company is investing for growth." if cd > 1.5 else
                                                       (" - it may be under-investing." if cd < 0.8 else " - roughly maintenance level.")))
    if g("dividends") is not None and g("net_income") and g("net_income") > 0:
        B.append(f"It paid out {g('dividends') / g('net_income'):.0%} of net income as dividends in FY{t}"
                 + (f" and spent {g('buybacks'):,.0f} on buybacks." if g("buybacks") else "."))
    for f in [f for f in flags if f["severity"] == "HIGH"][:4]:
        B.append(f"Red flag ({f['area']}): {f['meaning']} - see page {', '.join(map(str, f['pages'][:4]))}."
                 + (f" AI check: {f['ai']}" if f.get("ai") else ""))
    if not [f for f in flags if f["severity"] == "HIGH"]:
        B.append("No high-severity governance or audit warning signs were found in the full-report scan.")
    pts = {"G": 10, "A": 5, "R": 0}
    score = round(sum(pts[x[1]] for x in L_) / (10 * len(L_)) * 100) if L_ else None
    res["cap_note"] = ""
    if score is not None and high:
        score, res["cap_note"] = min(score, 45), "Capped at 45: high-severity audit/governance flag found - resolve it before trusting the numbers."
    if score is not None and altman and altman[max(altman)]["zone"] == "Distress":
        score, res["cap_note"] = min(score, 35), "Capped at 35: Altman Z'' is in the distress zone."
    res["score"] = score
    return res


# =================================================================== sheets
def _font(color="000000", bold=False, size=10, italic=False):
    return Font(name=F, color=color, bold=bold, size=size, italic=italic)


def _put(ws, ref, v, fmt=None, color="000000", bold=False, fill=None, wrap=False):
    c = ws[ref]; c.value = v; c.font = _font(color, bold)
    if fmt: c.number_format = fmt
    if fill: c.fill = fill
    if wrap: c.alignment = Alignment(wrap_text=True, vertical="top")
    return c


def _head(ws, r, labels, start=1):
    for i, h in enumerate(labels):
        _put(ws, f"{L(start + i)}{r}", h, bold=True, color="FFFFFF", fill=HEAD)


def write_sheets(wb, ctx, R, col, allyears, act, xr, C0):
    ins, flags, d, unit = ctx["insights"], ctx["flags"], ctx["data"], ctx["unit"]
    fy = [y for y in allyears if y not in act]

    # ------------------------------------------------ Insights dashboard (2nd tab)
    I = wb.create_sheet("Insights", 1)
    I.sheet_properties.tabColor = "00B050"; I.sheet_view.showGridLines = False
    _put(I, "A1", f"{ctx['company']} - analyst insights", bold=True).font = Font(name=F, bold=True, size=14, color="1F3864")
    _put(I, "A2", "Screening view built from the reported numbers and a scan of every page. Not a credit rating or investment advice.",
         color="595959").font = _font("595959", italic=True, size=9)
    _put(I, "A4", "FinAgent health score", bold=True)
    sc = ins.get("score")
    _put(I, "C4", sc if sc is not None else "n/a", "0", bold=True,
         fill=GREEN_F if (sc or 0) >= 70 else (AMBER_F if (sc or 0) >= 45 else RED_F))
    _put(I, "D4", "/100  (green = 10, amber = 5, red = 0 per area)  " + ins.get("cap_note", ""),
         color="C00000" if ins.get("cap_note") else "595959")
    _head(I, 6, ["Area", "Light", "What we found", "How to read it"])
    for i, (area, light, metric, why) in enumerate(ins["lights"]):
        r = 7 + i
        _put(I, f"A{r}", area, bold=True)
        _put(I, f"B{r}", {"G": "GREEN", "A": "AMBER", "R": "RED"}[light], bold=True,
             fill={"G": GREEN_F, "A": AMBER_F, "R": RED_F}[light])
        _put(I, f"C{r}", metric); _put(I, f"D{r}", why, color="595959")
    r = 8 + len(ins["lights"])
    _head(I, r, ["Top insights (auto-written from the numbers)", "", "", ""])
    for j, b in enumerate(ins["bullets"]):
        I.merge_cells(f"A{r+1+j}:D{r+1+j}")
        _put(I, f"A{r+1+j}", f"\u2022 {b}", wrap=True)
        I.row_dimensions[r + 1 + j].height = 28
    for c, w in {"A": 38, "B": 10, "C": 58, "D": 62}.items():
        I.column_dimensions[c].width = w

    # ------------------------------------------------ Ratios (live formulas)
    Rt = wb.create_sheet("Ratios", 2)
    Rt.sheet_properties.tabColor = "70AD47"; Rt.sheet_view.showGridLines = False
    _put(Rt, "A1", "Ratios & credit metrics (live formulas - change Assumptions and these update)", bold=True).font = Font(name=F, bold=True, size=14, color="1F3864")
    _put(Rt, "A2", f"Unit: {unit}. Forecast columns use the active scenario. Bank metrics are indicative.",
         color="595959").font = _font("595959", italic=True, size=9)
    _head(Rt, 4, ["Metric"] + [("FY%dA" if y in act else "FY%dE") % y for y in allyears])
    _put(Rt, f"{L(len(allyears) + 2)}4", "Formula", bold=True, color="FFFFFF", fill=HEAD)
    M = lambda k, c: f"Model!{c}{R[k]}"
    has = lambda k, y: d.get(k, {}).get(y) is not None
    bsy = lambda y: y in fy or has("total_assets", y)
    A = lambda k, y: f"Actuals!{L(C0 + act.index(y))}{xr[k]}" if y in act and k in xr and has(k, y) else None

    def safe(n, dn):
        return f"=IF({dn}<>0,{n}/{dn},0)"

    IGLAST = A("intangibles", act[-1]) or "0"      # intangibles held flat in forecast years

    rows = [
        ("GROWTH & MARGINS", None, None, None),
        ("Revenue growth", PCT, lambda y, c, p: f"=IF({M('rev', p)}<>0,{M('rev', c)}/{M('rev', p)}-1,0)" if p else None, "Revenue / prior - 1"),
        ("Gross margin", PCT, lambda y, c, p: safe(M('gp', c), M('rev', c)), "Gross profit / revenue"),
        ("EBITDA margin", PCT, lambda y, c, p: safe(M('ebitda', c), M('rev', c)), "EBITDA / revenue"),
        ("EBIT margin", PCT, lambda y, c, p: safe(M('ebit', c), M('rev', c)), "EBIT / revenue"),
        ("Net margin", PCT, lambda y, c, p: safe(M('ni', c), M('rev', c)), "Net income / revenue"),
        ("RETURNS", None, None, None),
        ("Return on equity (ROE)", PCT, lambda y, c, p: safe(M('ni', c), M('eq', c)) if bsy(y) else None, "Net income / equity"),
        ("Return on capital employed (ROCE)", PCT, lambda y, c, p: safe(M('ebit', c), f"({M('eq', c)}+{M('debt', c)})") if bsy(y) else None, "EBIT / (equity + debt)"),
        ("Return on assets (ROA)", PCT, lambda y, c, p: safe(M('ni', c), M('ta', c)) if bsy(y) else None, "Net income / total assets"),
        ("Asset turnover", X, lambda y, c, p: safe(M('rev', c), M('ta', c)) if bsy(y) else None, "Revenue / total assets"),
        ("WORKING CAPITAL", None, None, None),
        ("Receivable days (DSO)", D1, lambda y, c, p: f"=IF({M('rev', c)}<>0,{M('ar', c)}/{M('rev', c)}*365,0)" if bsy(y) else None, "AR / revenue x 365"),
        ("Inventory days (DIO)", D1, lambda y, c, p: f"=IF({M('cogs', c)}<>0,{M('inv', c)}/{M('cogs', c)}*365,0)" if bsy(y) else None, "Inventory / COGS x 365"),
        ("Payable days (DPO)", D1, lambda y, c, p: f"=IF({M('cogs', c)}<>0,{M('ap', c)}/{M('cogs', c)}*365,0)" if bsy(y) else None, "AP / COGS x 365"),
        ("Cash conversion cycle (days)", D1, "CCC", "DSO + DIO - DPO"),
        ("CASH QUALITY", None, None, None),
        ("Cash from operations / net income", X, lambda y, c, p: safe(M('cfo', c), M('ni', c)) if (y in fy or has("cfo", y)) else None, "Above 1.0x = profits are cash-backed"),
        ("Free cash flow (CFO - capex)", NUM, lambda y, c, p: f"={M('cfo', c)}-{M('capex', c)}" if (y in fy or (has("cfo", y) and has("capex", y))) else None, "CFO - capex"),
        ("FCF margin", PCT, "FCFM", "FCF / revenue"),
        ("Capex / D&A", X, lambda y, c, p: safe(M('capex', c), M('da', c)) if (y in fy or has("capex", y)) else None, ">1 = growing asset base"),
        ("LEVERAGE & BANK METRICS", None, None, None),
        ("Debt / equity", X, lambda y, c, p: safe(M('debt', c), M('eq', c)) if bsy(y) else None, "Total debt / equity"),
        ("Net debt (debt - cash - investments)", NUM, lambda y, c, p: f"={M('debt', c)}-{M('cash', c)}-{M('sec', c)}" if bsy(y) else None, "Negative = net cash"),
        ("Net debt / EBITDA", X, "NDE", "Banks prefer < 3x"),
        ("Interest coverage (EBIT / interest)", X, lambda y, c, p: safe(M('ebit', c), M('int', c)), "Banks prefer > 3x"),
        ("TOL / TNW", X, lambda y, c, p: (f"=IF(({M('eq', c)}-{A('intangibles', y) or 0})<>0,{M('tl', c)}/({M('eq', c)}-{A('intangibles', y) or 0}),0)" if y in act else
                                         f"=IF(({M('eq', c)}-{IGLAST})<>0,{M('tl', c)}/({M('eq', c)}-{IGLAST}),0)") if bsy(y) else None,
         "Total outside liabilities / tangible net worth (Indian banks: < 3x)"),
        ("Current ratio", X, lambda y, c, p: safe(A('total_current_assets', y), A('total_current_liabilities', y)) if A('total_current_assets', y) and A('total_current_liabilities', y) else None,
         "Current assets / current liabilities (actual years)"),
        ("Working capital finance ceiling (75% of CA less other CL)", NUM, lambda y, c, p: (f"=MAX(0,0.75*{A('total_current_assets', y)}-({A('total_current_liabilities', y)}-{A('st_debt', y) or 0}))"
                                                                       if A('total_current_assets', y) and A('total_current_liabilities', y) else None),
         "Before comparing with actual margin; the full MPBF working is on CMA_Data for Indian companies"),
        ("DSCR (proxy)", X, lambda y, c, p: f"=IF(({M('int', c)}+{M('debt', c)}/$B${TENOR})<>0,({M('ni', c)}+{M('da', c)}+{M('int', c)})/({M('int', c)}+{M('debt', c)}/$B${TENOR}),0)" if bsy(y) else None,
         "(NI + D&A + interest) / (interest + debt / tenor). Banks want > 1.25x"),
        ("Dividend payout", PCT, lambda y, c, p: safe(M('div', c), M('ni', c)), "Dividends / net income"),
        ("Effective tax rate", PCT, lambda y, c, p: safe(M('tax', c), M('pretax', c)), "Tax / pre-tax income"),
    ]
    r = 5
    rowof = {}
    TENOR_ROW = TENOR = 5 + len(rows) + 1          # row of the debt-tenor input (lambdas read TENOR late)
    for lab, fmt, fn, note in rows:
        if fmt is None:
            _put(Rt, f"A{r}", lab, bold=True, fill=SUB)
            for j in range(len(allyears) + 1):
                Rt[f"{L(2 + j)}{r}"].fill = SUB
            r += 1
            continue
        rowof[lab] = r
        _put(Rt, f"A{r}", lab)
        for j, y in enumerate(allyears):
            c = col[y]; p = col[allyears[j - 1]] if j else None
            rc = L(2 + j)
            if fn == "CCC":
                f = f"={rc}{rowof['Receivable days (DSO)']}+{rc}{rowof['Inventory days (DIO)']}-{rc}{rowof['Payable days (DPO)']}" if bsy(y) else None
            elif fn == "FCFM":
                f = f"=IF({M('rev', c)}<>0,{rc}{rowof['Free cash flow (CFO - capex)']}/{M('rev', c)},0)" if Rt[f"{rc}{rowof['Free cash flow (CFO - capex)']}"].value else None
            elif fn == "NDE":
                f = f"=IF({M('ebitda', c)}<>0,{rc}{rowof['Net debt (debt - cash - investments)']}/{M('ebitda', c)},0)" if bsy(y) else None
            else:
                f = fn(y, c, p)
            if f:
                _put(Rt, f"{rc}{r}", f, fmt)
                if y in fy:
                    Rt[f"{rc}{r}"].fill = PatternFill("solid", fgColor="F2F2F2")
        _put(Rt, f"{L(len(allyears) + 2)}{r}", note, color="595959")
        r += 1
    _put(Rt, f"A{TENOR_ROW}", "Assumed debt tenor for DSCR proxy (years)", bold=True)
    _put(Rt, f"B{TENOR_ROW}", 5, "0", "0000FF", True, PatternFill("solid", fgColor="FFFF00"))
    Rt.column_dimensions["A"].width = 40
    for j in range(len(allyears)):
        Rt.column_dimensions[L(2 + j)].width = 11
    Rt.column_dimensions[L(len(allyears) + 2)].width = 60
    Rt.freeze_panes = "B5"

    # ------------------------------------------------ Forensic
    Fz = wb.create_sheet("Forensic", 3)
    Fz.sheet_properties.tabColor = "C00000"; Fz.sheet_view.showGridLines = False
    _put(Fz, "A1", "Forensic & distress scores", bold=True).font = Font(name=F, bold=True, size=14, color="1F3864")
    _put(Fz, "A2", "Computed from the Actuals tab at build time. Missing inputs are treated as neutral and marked. Screening only.",
         color="595959").font = _font("595959", italic=True, size=9)
    fo = ins["forensic"]; r = 4
    _head(Fz, r, ["Altman Z'' (emerging markets)", "Year", "Z''", "Zone", "X1 WC/TA", "X2 RE/TA", "X3 EBIT/TA", "X4 BE/TL"])
    for y, a in sorted(fo["altman"].items()):
        r += 1
        vals = [None, str(y), a["z"], a["zone"] + (" (approx.)" if a["approx"] else "")] + list(a["x"])
        for j, v in enumerate(vals[1:], start=2):
            _put(Fz, f"{L(j)}{r}", v, "0.00" if isinstance(v, float) else None,
                 fill={"Safe": GREEN_F, "Grey": AMBER_F, "Distress": RED_F}.get(a["zone"]) if j == 4 else None)
    r += 1; _put(Fz, f"A{r}", "Z'' = 6.56 X1 + 3.26 X2 + 6.72 X3 + 1.05 X4.  > 2.6 safe, 1.1-2.6 grey, < 1.1 distress.", color="595959")
    r += 2
    pio = fo["piotroski"]
    _head(Fz, r, ["Piotroski F-score" + (f" FY{pio['year']}" if pio else ""), "Pass?", "", ""])
    if pio:
        for name, ok in pio["tests"]:
            r += 1; _put(Fz, f"A{r}", name)
            _put(Fz, f"B{r}", "n/a" if ok is None else ("PASS" if ok else "FAIL"), bold=True,
                 fill=GREY_F if ok is None else (GREEN_F if ok else RED_F))
        r += 1; _put(Fz, f"A{r}", f"Score: {pio['score']} of {pio['of']} available tests (8-9 strong, 0-3 weak)", bold=True)
    else:
        r += 1; _put(Fz, f"A{r}", "Needs two balance-sheet years.", color="595959")
    r += 2
    ben = fo["beneish"]
    _head(Fz, r, ["Beneish M-score" + (f" FY{ben['year']}" if ben else ""), "Index", "", ""])
    if ben:
        for name, v in ben["parts"]:
            r += 1; _put(Fz, f"A{r}", name); _put(Fz, f"B{r}", v, "0.000")
        r += 1; _put(Fz, f"A{r}", "M-score", bold=True)
        _put(Fz, f"B{r}", ben["m"], "0.00", bold=True, fill=RED_F if ben["flag"] else GREEN_F)
        r += 1; _put(Fz, f"A{r}", "M > -1.78 resembles past manipulators. Very fast growth (SGI) can push it up for honest companies too.", color="595959")
    r += 2
    cc, yrs = fo["cash_conversion"]
    _put(Fz, f"A{r}", "Cash conversion (sum CFO / sum net income)", bold=True)
    _put(Fz, f"B{r}", cc, X); _put(Fz, f"C{r}", f"FY{yrs[0]}-FY{yrs[-1]}" if yrs else "")
    r += 1
    _put(Fz, f"A{r}", "Sloan accrual ratio (NI - CFO) / total assets", bold=True)
    _put(Fz, f"B{r}", fo["sloan"], PCT); _put(Fz, f"C{r}", "Above +10% = earnings rely on accruals", color="595959")
    Fz.column_dimensions["A"].width = 52
    for c in "BCDEFGH":
        Fz.column_dimensions[c].width = 13

    # ------------------------------------------------ Red flags
    Rf = wb.create_sheet("Red_Flags", 4)
    Rf.sheet_properties.tabColor = "FF0000"; Rf.sheet_view.showGridLines = False
    _put(Rf, "A1", f"Red-flag scan of all {ctx.get('pages_scanned', '')} pages", bold=True).font = Font(name=F, bold=True, size=14, color="1F3864")
    _put(Rf, "A2", "Keyword + context rules (negations like 'no material weakness' are skipped). Always open the page to confirm.",
         color="595959").font = _font("595959", italic=True, size=9)
    _head(Rf, 4, ["Severity", "Area", "What it means", "Pages", "Sentence found (first hit)", "AI view", "Reference", "Next step for the CA", "Status", "Remarks"])
    for i, f in enumerate(flags):
        r = 5 + i
        _put(Rf, f"A{r}", f["severity"], bold=True, fill={"HIGH": RED_F, "MEDIUM": AMBER_F, "INFO": GREY_F}[f["severity"]])
        _put(Rf, f"B{r}", f["area"]); _put(Rf, f"C{r}", f["meaning"], wrap=True)
        _put(Rf, f"D{r}", ", ".join(map(str, f["pages"])) + (" ..." if f["count"] >= 12 else ""), wrap=True)
        _put(Rf, f"E{r}", f["snippet"], wrap=True); _put(Rf, f"F{r}", f.get("ai", ""), wrap=True)
        _put(Rf, f"G{r}", f.get("ca_ref", ""), wrap=True); _put(Rf, f"H{r}", f.get("ca_step", ""), wrap=True)
        _put(Rf, f"I{r}", "Open", color="0000FF")
        for cc in "ABI":
            Rf[f"{cc}{r}"].alignment = Alignment(vertical="top")
        Rf.row_dimensions[r].height = 62
    if not flags:
        _put(Rf, "A5", "No matches.")
    for c, w in {"A": 10, "B": 20, "C": 34, "D": 14, "E": 80, "F": 24, "G": 26, "H": 44, "I": 10, "J": 30}.items():
        Rf.column_dimensions[c].width = w
    Rf.freeze_panes = "A5"

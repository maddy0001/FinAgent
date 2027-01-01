"""
explain.py - how every chart and figure is worked out, in plain words and with the company's own numbers.

build(D) takes the page data from view.collect and returns [{id, area, title, how, example}]. The same list feeds three places:
"How is this calculated?" under each chart, the section "How everything is calculated", and the Excel tab How_Calculated.
selftest.py fails when a chart on the page has no entry here.
"""
from advice import group
from model_writer import DRIVERS


def build(D):
    act, t, p = D["act"], len(D["act"]) - 1, len(D["act"]) - 2 if D["has_prev"] else None
    fig = {f["key"]: f["v"] for f in D["figs"]}
    v = lambda k, i=t: fig[k][i] if k in fig and i is not None else None
    z = lambda k, i=t: v(k, i) or 0
    n = lambda x: group(x * (1 + 1e-9), D["india"]) if x else "0"          # halves round up, as on the page
    pc = lambda x, d=1: f"{x * 100:.{d}f}%"
    fy, fin = f"FY{act[t]}", D["fin_co"]
    nxt, last = f"FY{act[t] + 1}", f"FY{act[p]}" if p is not None else ""
    have = lambda *ks: all(v(k) is not None for k in ks)
    unit = D["unit"]
    out = []

    def add(id_, area, title, how, example=""):
        out.append({"id": id_, "area": area, "title": title, "how": how.replace(" x ", " \u00d7 "), "example": example.replace(" x ", " \u00d7 ")})

    rev, ebit, pat, pbt, eq, ta, cfo = (v(k) for k in ("revenue", "ebit", "net_income", "pretax", "equity", "total_assets", "cfo"))
    fc, cash, debt = z("interest_expense"), z("cash") + z("securities"), z("debt")

    # ------------------------------------------------ overview
    calc = next((f["calc"][t] for f in D["figs"] if f["key"] == "ebit"), False)
    add("kpi", "Overview", "Main figures", "Sales, profit after tax, cash from operations and net worth are read from the report. " +
        ("Operating profit = profit before tax + finance costs - other income, before one-off items. " if calc else "Operating profit is the figure in the report. ") +
        "Cash after all loans = cash + short-term investments - borrowings. The change is this year ÷ last year - 1.",
        " ".join(x for x in [f"{fy} operating profit: {n(pbt)} + {n(fc)} - {n(z('other_income') + D['last']['interest_income'])}" + (f" - ({n(z('exceptional'))}) of one-off items" if z("exceptional") else "") + f" = {n(ebit)}." if calc and have("pretax", "ebit") and
                             abs(pbt + fc - z("other_income") - D["last"]["interest_income"] - z("exceptional") - ebit) < max(1, .002 * abs(ebit)) else "",
                             f"Cash after all loans: {n(cash)} - {n(debt)} = {n(cash - debt)}." if ta is not None else ""] if x))
    c = {k: sum(x["light"] == k for x in D["lights"]) for k in "GAR"}
    tot = len(D["lights"])
    if D["score"] is not None:
        add("score", "Overview", "Financial health score", "Each signal gives 10 points when good, 5 when it needs a look and 0 when it is a concern. The score is the points earned out of the most possible, times 100. "
            "All signals count the same. It is capped at 45 when a serious audit or governance warning is found, and at 35 when the Altman score shows distress. The weights are a simple choice made for this tool, not a published standard.",
            f"{c['G']} good, {c['A']} to watch, {c['R']} concern: ({c['G']} x 10 + {c['A']} x 5) ÷ {tot * 10} x 100 = {round((c['G'] * 10 + c['A'] * 5) / (tot * 10) * 100)}." + (f" {D['cap_note']}" if D["cap_note"] else ""))
    sig = ["Growth: average sales growth a year. Good above 10%, a concern below 0%.", "Profitability: operating margin. Good above 15% if it has not dropped more than 2 points, a concern at 5% or less.",
           "Cash quality: cash from operations ÷ profit after tax, all years together. Good from 90%, a concern below 70%.", "Working capital: growth of receivables less growth of sales. Good up to 5 points, a concern above 15 points.",
           "Leverage: (borrowings - cash) ÷ (operating profit + depreciation). Good below 1, a concern from 3.",
           "Altman Z'': 6.56 x working capital ÷ assets + 3.26 x retained earnings ÷ assets + 6.72 x operating profit ÷ assets + 1.05 x net worth ÷ liabilities. Safe above 2.6, distress below 1.1. Net worth is used when retained earnings are not found.",
           "Beneish M: eight ratios that compare this year with last year, such as receivables to sales and gross margin. Above -1.78 looks like companies that manipulated their profits.",
           "Piotroski F: nine yes or no tests on profit, cash, debt and efficiency. Good when 70% of the tests are passed, a concern below 45%.", "Governance and audit: a serious warning in the report is a concern, a medium one needs a look."]
    pio, ben, alt = D["piotroski"], D["beneish"], D["altman"]
    add("signals", "Overview", "Signals behind the score", "\n".join(sig), " ".join(x for x in [f"Altman Z'' {alt['z']:.2f}." if alt else "", f"Beneish M {ben['m']:.2f}." if ben else "", f"Piotroski {pio['score']} of {pio['of']}." if pio else ""] if x) + " Every input is on the Forensic tab in Excel.")

    # ------------------------------------------------ results
    gr = D["assump"]["growth"]
    add("p1", "Results", "Sales", "Past years are revenue from operations in the report." + ("" if fin else " Each estimate is the year before x (1 + sales growth). The growth rates are on the Assumptions tab in Excel."),
        "" if fin or not rev else f"{nxt}: {n(rev)} x (1 + {pc(gr[0])}) = {n(rev * (1 + gr[0]))}.")
    add("p2", "Results", "Operating profit and profit after tax", "Past years come from the report." + ("" if fin else " Estimates: operating profit = sales less costs at this year's share of sales. Profit after tax = (operating profit - interest + other income) less tax at the company's own rate."),
        "" if fin else f"{nxt}: operating profit {n(D['forecast']['Base']['rows'][0]['ebit'])}, profit after tax {n(D['forecast']['Base']['rows'][0]['ni'])}. Tax rate used: {pc(D['shared']['tax'])}.")
    br = D["advice"]["bridge"]
    if br:
        big = max(br[1:-1], key=lambda x: abs(x["v"]))
        add("p3", "Results", "Why profit changed", "Each step is this year's amount less last year's. A cost that went up is shown as a minus. \"Other costs\" is what is left over, so the steps always add up to the change in profit.",
            f"{n(br[0]['v'])} in {last} and {n(br[-1]['v'])} in {fy}: a change of {n(br[-1]['v'] - br[0]['v'])}. Largest step: {big['name'].lower()}, {n(big['v'])}.")
    cost = D["advice"]["cost"]
    if cost:
        x = cost[-1]
        add("p4", "Results", "Where every 100 of sales goes", "Each cost ÷ sales x 100. \"Other expenses\" is the rest: sales + other income - the costs listed - profit.",
            f"{fy}: " + ", ".join(f"{lab} {x[k]:.1f}" for k, lab in (("materials", "materials"), ("people", "staff"), ("other", "other expenses"), ("da", "depreciation"), ("finance", "finance cost"), ("tax", "tax"), ("profit", "profit")) if abs(x[k]) > .05) + ".")
    if rev:
        add("p5", "Results", "Margins", "EBITDA margin = (operating profit + depreciation) ÷ sales. Operating margin = operating profit ÷ sales. Net margin = profit after tax ÷ sales. Other income is not in the first two.",
            " ".join(x for x in [f"EBITDA margin: ({n(ebit)} + {n(z('da'))}) ÷ {n(rev)} = {pc((ebit + z('da')) / rev)}. Operating margin: {n(ebit)} ÷ {n(rev)} = {pc(ebit / rev)}." if ebit is not None else "", f"Net margin: {n(pat)} ÷ {n(rev)} = {pc(pat / rev)}." if pat is not None else ""] if x))
    if ta:
        known = cash + z("receivables") + z("inventory") + z("ppe")
        add("b1", "Results", "What it owns", "Year-end amounts from the balance sheet. \"Other assets\" = total assets less the four items shown.", f"Other assets: {n(ta)} - {n(known)} = {n(max(0, ta - known))}.")
        known = z("equity") + debt + z("payables")
        add("b2", "Results", "Who paid for it", "Year-end amounts from the balance sheet. \"Other dues\" = total assets less net worth, borrowings and trade payables.", f"Other dues: {n(ta)} - {n(known)} = {n(max(0, ta - known))}.")
    add("b3", "Results", "Profit against cash", "Both figures are read from the report. Cash from operations ÷ profit after tax shows how much of the profit came in as cash. Below 70% over several years needs a reason.",
        f"{fy}: {n(cfo)} ÷ {n(pat)} = {pc(cfo / pat, 0)}." if cfo is not None and pat and pat > 0 else "")
    wc = D["advice"]["wc"].get(act[t]) or {}
    if wc.get("dso") is not None:
        ex = [f"Customers: {n(z('receivables'))} ÷ {n(rev)} x 365 = {wc['dso']:.0f} days."]
        if wc.get("dio") and z("inventory") > .01 * rev:
            ex.append(f"Stock: {n(z('inventory'))} ÷ {n(z('cogs'))} x 365 = {wc['dio']:.0f} days.")
        if wc.get("dpo"):
            ex.append(f"Suppliers: {n(z('payables'))} ÷ {n(z('cogs'))} x 365 = {wc['dpo']:.0f} days.")
        add("b4", "Results", "Days money is tied up", "Customers pay in: trade receivables ÷ sales x 365. Stock held for: inventory ÷ cost of sales x 365. Suppliers paid in: trade payables ÷ cost of sales x 365. Year-end balances are used. Where a company reports no cost of materials, such as an IT company, staff cost is the cost of sales.", " ".join(ex))
    uses = [(lab, z(k)) for lab, k in (("capital spending", "capex"), ("dividends", "dividends"), ("buybacks", "buybacks"), ("loans repaid", "debt_repaid")) if z(k)]
    if cfo is not None:
        add("b5", "Results", "Where the cash went", "All amounts come from the cash flow statement. \"Left over\" = cash from operations less the items shown. New loans and investments bought or sold are not included, so it differs from the change in the bank balance.",
            f"{n(cfo)}" + "".join(f" - {n(x)} ({lab})" for lab, x in uses) + f" = {n(cfo - sum(x for _, x in uses))}.")
    if eq and eq > 0 and pat is not None:
        add("r1", "Results", "Return on the money invested", "Return on equity = profit after tax ÷ net worth. Return on capital employed = operating profit ÷ (net worth + borrowings). Year-end balances are used. The Schedule III ratios use averages when two reports are given, so they can differ.",
            f"Return on equity: {n(pat)} ÷ {n(eq)} = {pc(pat / eq)}." + (f" Return on capital employed: {n(ebit)} ÷ ({n(eq)} + {n(debt)}) = {pc(ebit / (eq + debt))}." if ebit is not None and not fin else ""))
        du = D["advice"]["dupont"].get(act[t])
        add("r2", "Results", "Why return on equity changed", "The DuPont method: return on equity = net margin x (sales ÷ assets) x (assets ÷ net worth). The change is shared between the three parts in proportion to the logarithm of each one's change, so that they add up exactly.",
            f"{fy}: {pc(du['margin'])} x {du['turnover']:.2f} x {du['leverage']:.2f} = {pc(du['roe'])}." if du else "")
    if debt and not fin:
        add("r3", "Results", "Loans against cash", "Loans = long-term and short-term borrowings, without lease dues. Cash = cash, bank balances and short-term investments. Interest cover = operating profit ÷ finance costs.",
            f"{n(debt)} of loans against {n(cash)} of cash." + (f" Interest cover: {n(ebit)} ÷ {n(fc)} = {ebit / fc:.1f} times." if fc and ebit is not None else ""))
    if pbt and pbt > 0 and v("tax") is not None:
        add("r4", "Results", "Tax as a share of profit", "Tax expense (current and deferred) ÷ profit before tax.", f"{n(v('tax'))} ÷ {n(pbt)} = {pc(v('tax') / pbt)}.")

    # ------------------------------------------------ looking ahead
    if not fin:
        up = {k: (a, b) for k, _l, _f, a, b in DRIVERS}
        ai = D["assump_reason"].startswith("AI-suggested")
        add("f1", "Looking ahead", "Profit after tax, three cases", ("The AI suggested sales growth or margin for the base case, within fixed limits. " if ai else "Base case: sales growth starts at last year's rate (kept between -10% and 25%) and moves toward 5% a year. Margins and days stay as they are. ") +
            f"Good case: sales growth {up['growth'][0] * 100:+.0f} points a year, gross margin {up['gm'][0] * 100:+.1f} points and capital spending {up['capex'][0] * 100:+.1f} points of sales. Weak case: sales growth {up['growth'][1] * 100:+.0f} points, gross margin {up['gm'][1] * 100:+.0f} points, "
            f"{up['dio'][1]} more days of stock and capital spending {up['capex'][1] * 100:+.1f} points. The gaps between the cases are assumptions of this tool. You can change them on the Assumptions tab.",
            "Base case sales growth: " + ", ".join(f"FY{y} {pc(g)}" for y, g in zip(D["fy"], gr)) + ".")
        r0, L = D["forecast"]["Base"]["rows"][0], D["last"]
        add("whatif", "Looking ahead", "Try your own numbers", "Sales = last year x (1 + growth). Operating profit = sales x (this year's operating margin + your change). Less interest on current borrowings, plus other income, less tax. "
            "Cash released or tied up = change in receivables and stock at the days you set.",
            f"Starting point: operating margin {pc(L['ebit'] / L['revenue']) if L['revenue'] else 'n/a'}, other income {n(D['shared']['other_income'])}, tax {pc(D['shared']['tax'])}" + (f", interest rate {pc(D['shared']['int_rate'])}" if L["debt"] else "") + ".")
    P = D["pred"] or {}
    R = P.get("range")
    if R:
        T, s = P["tested"], R["sales"]
        add("q1", "Looking ahead", "Sales in the next three years", f"Nine ratios of this company are compared with {n(T['rows'])} past company-years. The {R['n']} closest are kept (k-nearest neighbours). Year one uses what happened to their sales next. Years two and three add random draws from all companies, 4,000 paths in total. "
            f"The bands hold the middle 50% and 80% of the results, widened by 15% so that they held 8 of 10 real results in tests on later years." + (f" For Indian companies, growth is moved up by {R['shift']} points, learnt from Nifty 500 companies." if R["shift"] else ""),
            f"{nxt}: middle {n(s[0][2])}, and 8 of 10 cases between {n(s[0][0])} and {n(s[0][4])}.")
        add("chances", "Looking ahead", f"Chances for {nxt}", "A logistic regression for each risk: chance = 1 ÷ (1 + e^-(start + the sum of weight x ratio)). The ratios are sales growth, operating margin and its change, sales to assets, liabilities to assets, cash from operations to assets, accruals, current ratio and asset growth. "
            f"The weights were learnt from US listed companies. \"Higher than usual\" means at least 1.5 times the average company, and \"lower\" means two thirds or less. A risk is left out when it has already happened this year.",
            " ".join(f"{k['label']}: {k['p'] * 100:.0f} of 100, against {k['usual'] * 100:.0f} for the average company." for k in P["risks"]))
        add("q2", "Looking ahead", "What happened next to similar companies", f"Each bar counts how many of the {R['n']} closest companies had that change in sales in the following year. Changes below -40% and above 60% are in the first and last bar.", f"Sales grew in {R['grew']} of {R['n']}. The middle company grew {pc(R['growth'][2])}.")
        b = R["profit"]
        add("q3", "Looking ahead", f"Operating profit in {nxt}", "For each similar company: this year's sales x (1 + its next growth) x (this year's operating margin + its next change in margin). The bar shows the middle 50% and 80% of the results.", f"Middle {n(b[2])}, and 8 of 10 cases between {n(b[0])} and {n(b[4])}. This year: {n(ebit)}.")
    if not fin and rev and ebit is not None:
        mats = 0 if v("employee") is not None and v("employee") == v("cogs") else z("cogs")
        staff, dep = z("employee"), z("da")
        oth = max(rev - ebit - mats - staff - dep, 0)
        add("d1", "Looking ahead", "Which change moves profit most", "Each line changes one item by 1% for a full year. Price: 1% of sales. Quantity: 1% of (sales - materials - half of other expenses). Costs: 1% of that cost. Interest: one point on current borrowings. Other expenses = sales less operating profit, materials, staff and depreciation.",
            f"Price: 1% of {n(rev)} = {n(rev * .01)}. Quantity: 1% of ({n(rev)} - {n(mats)} - {n(oth / 2)}) = {n((rev - mats - oth / 2) * .01)}.")
        vr, fixed = (mats + oth / 2) / rev, staff + dep + fc + oth / 2
        add("d2", "Looking ahead", "Break-even", "Break-even sales = fixed costs ÷ (1 - variable costs ÷ sales). Variable: materials and the share of other expenses that you set. Fixed: staff, depreciation, finance costs and the rest. A report does not split costs this way, so treat it as an estimate.",
            f"With half of other expenses variable: {n(fixed)} ÷ (1 - {pc(vr)}) = {n(fixed / (1 - vr))}." if vr < 1 else "Variable costs are above sales.")
        w, val = D["wacc"], D["val"]
        b = D["forecast"]["Base"]
        add("implied", "Looking ahead", "Value per share, and what the share price assumes", "Free cash flow = operating profit after tax + depreciation - capital spending - extra working capital. Five years of it, and a final value growing at a fixed rate, are brought to today's money at the cost of capital. Add cash, take off loans, divide by the number of shares. "
            "To find what the price assumes, sales growth is raised or lowered by the same points each year until the value equals the share price.",
            f"Cost of capital: {pc(val['we'], 0)} x ({pc(val['rf'])} + {val['beta']:g} x {pc(val['erp'])}) + {pc(1 - val['we'], 0)} x {pc(val['kd'])} x (1 - {pc(D['shared']['tax'])}) = {pc(w)}. Growth after five years: {pc(val['g'])}." + (f" Value per share, base case: {n(b['vps'])}." if b["vps"] else ""))

    # ------------------------------------------------ comparison and ideas
    if P.get("peers"):
        tb = P["peers"]["tables"][P["peers"]["sector"]]
        x = tb["rows"][0]
        add("peers", "Comparison and ideas", "Against other companies", "Each ratio is placed between the percentiles (5, 10, 25, 50, 75, 90, 95) of the same ratio in the chosen group. Return on equity = profit ÷ net worth. Cash share = cash from operations ÷ profit. Days = receivables or stock ÷ sales x 365. "
            "A tick or a warning appears only in the best or worst quarter. The percentiles are not updated by themselves.", f"{x['label']}: higher than {x['at']} of 100 among {tb['n']} companies in {P['peers']['sector']}.")
    if D["advice"]["ideas"]:
        i = next((i for i in D["advice"]["ideas"] if i["amount"]), None)
        add("ideas", "Comparison and ideas", "Ideas for the company", "Cost ideas: the rise in that cost's share of sales x sales. Customers and stock: the extra days x sales or cost per day, which is a one-time release of cash. Borrowing: 1% of current loans. "
            "Return on money invested: (operating profit after tax ÷ (net worth + loans) - cost of capital) x money invested.", f"{i['title']}: {i['amount_text']}." if i else "")

    # ------------------------------------------------ CA work
    if D["advice"]["limits"]:
        add("lim", "CA work", "Legal limits", "The figure is converted to crore and compared with the limit in the law. \"Check\" means that the answer depends on something the report does not show, such as paid-up capital or the status of the company.", f"Limits as of {D['advice']['limits_date']}.")
    if D["sch3"]:
        x = next((x for x in D["sch3"] if x["cy"] is not None and x["ch"] is not None), None)
        f = lambda a, u: pc(a) if u == "%" else f"{a:.2f}"
        add("sch", "CA work", "Schedule III ratios", "The formula is under each ratio's name. Change = (this year - last year) ÷ last year. Schedule III asks for an explanation above 25%. The draft names the part that moved most.",
            f"{x['name']}: {f(x['cy'], x['unit'])} against {f(x['py'], x['unit'])}, a change of {pc(x['ch'])}." if x else "")
    if not fin and p is not None:
        k0 = ("profit before tax", pbt, .05) if pbt and pbt > 0 else ("revenue", rev or 0, .005)
        add("rev", "CA work", "Materiality and analytical review", "Materiality = the base you choose x the percentage. Performance materiality = 75% of it. A line is marked \"Yes\" when it moved by more than performance materiality and by more than 10%.",
            f"{pc(k0[2])} of {k0[0]} {n(k0[1])} = {n(k0[1] * k0[2])}. Performance materiality: {n(k0[1] * k0[2] * .75)}.")
    if D["advice"]["questions"]:
        add("ask", "CA work", "Questions for the client", "Each question comes from a rule, such as collection slower by 2 days, tax outside 20% to 30% of profit, cash below 70% of profit, or a serious warning in the report.", f"{len(D['advice']['questions'])} rules matched this report.")
    B = D["bank"]
    if B:
        add("bank", "CA work", "Bank finance", "Tandon method II: working capital gap = current assets - current liabilities other than bank borrowings. The bank may lend the gap less the larger of 25% of current assets and the actual net working capital. Turnover method: 20% of sales. Each bank has its own policy.",
            f"Gap {n(B['gap'])} - {n(max(B['margin'], B['nwc']))} = {n(B['gap'] - max(B['margin'], B['nwc']))}" + (", so 0." if B["gap"] - max(B["margin"], B["nwc"]) < 0 else "."))
    add("fl", "CA work", "Warning signs", "Every page is searched for fixed phrases, such as \"qualified opinion\" or \"default in repayment\". Sentences that deny the problem, and standard audit wording, are skipped. High, medium or information is set for each phrase beforehand.", f"{len(D['flags'])} found in {n(D['pages'])} pages.")
    if D["newest_pages"] and any(f["pages"] for f in D["flags"]):
        add("w1", "CA work", "Where the warnings are", "One mark for each page on which a phrase was found. Many marks close together often mean one note, not many problems.")
    add("wording", "CA work", "New in this year's wording", "Every sentence on an important topic is compared with all sentences of last year's report by the words they share (Jaccard similarity). It is listed when the best match shares less than 34% of the words. Numbers are ignored.",
        f"{len(D['changes'])} new statements." if D["two_years"] else "Needs last year's report.")
    add("find", "CA work", "Find in the report", "Pages are ranked by how often your words appear and how rare those words are in the report (BM25)." + (" The AI then writes an answer from the best passages only." if D["version"] != "fast" else ""))
    add("src", "CA work", "Figures and sources", "Figures are read from the statements, with the page shown. \"Calculated\" figures come from other lines. The checks test the arithmetic, for example assets = liabilities + net worth. A pass means that the figures agree with each other, so still compare the main ones with the PDF.",
        f"{sum(a['status'] == 'PASS' for a in D['audit'])} checks passed, {sum(a['status'] == 'FAIL' for a in D['audit'])} failed.")
    add("c3", "3D view", "3D view", "The same figures as the flat charts." + ("" if fin else " \"What could happen next year\" works out profit after tax with the formula of \"Try your own numbers\", for 49 pairs of sales growth and change in margin."))
    return out

"""
advice.py - turns the figures into things people can act on.

  ideas      for the company: where money is stuck, what changed, and what one step is worth
  questions  for the CA: what to ask the client and which document to request
  limits     for the CA: which legal size limits the reported figures cross (Indian companies)
  cost, dupont, bridge, working capital   numbers behind the charts

Every figure is calculated here from the report, never by the AI. Legal limits were checked on LIMITS_DATE.
"""
LIMITS_DATE = "1 January 2027"
TO_CRORE = {"crores": 1, "lakhs": 0.01, "millions": 0.1, "thousands": 1e-4, "billions": 100, "rupees": 1e-7}


BIG = [False]          # large companies: no decimals


def group(x, india, dec=None):
    """1,78,650 for Indian reports, 178,650 otherwise."""
    dec = (0 if abs(x) >= 1000 or (BIG[0] and abs(x) >= 10) else 1 if abs(x) >= 100 else 2) if dec is None else dec
    s = f"{abs(x):,.{dec}f}"
    if india:
        whole, _, frac = f"{abs(x):.{dec}f}".partition(".")
        head, tail = whole[:-3], whole[-3:]
        parts = []
        while len(head) > 2:
            parts.insert(0, head[-2:]); head = head[:-2]
        if head:
            parts.insert(0, head)
        s = ",".join(parts + [tail]) + ("." + frac if frac else "")
    return ("-" if x < 0 else "") + s


def one_unit(unit):
    return {"crores": "crore", "lakhs": "lakh", "millions": "million", "thousands": "thousand", "billions": "billion"}.get(unit, unit)


def build(d, act, ctx):
    t = act[-1]
    p = act[-2] if len(act) > 1 and act[-2] == act[-1] - 1 else None
    india, unit = ctx["india"], ctx["unit"]
    BIG[0] = max([abs(v) for v in d.get("revenue", {}).values()], default=0) >= 10000
    g = lambda k, y=t: d.get(k, {}).get(y) if y is not None else None
    z = lambda k, y=t: g(k, y) or 0
    dv = lambda a, b: a / b if a is not None and b not in (None, 0) else None
    cur = "\u20b9" if india else ""
    m = lambda x: f"{'-' if x < 0 else ''}{cur}{group(abs(x), india)} {one_unit(unit)}"
    pc = lambda x, n=1: f"{x * 100:.{n}f}%"
    rev, ebit, pat, pbt, eq, ta = (g(k) for k in ("revenue", "ebit", "net_income", "pretax", "equity", "total_assets"))
    out = {"ideas": [], "questions": [], "limits": [], "cost": [], "dupont": {}, "bridge": [], "wc": {}, "limits_date": LIMITS_DATE}
    if ctx.get("financial_co"):
        return out
    idea = lambda title, amount, text, how, kind="watch": out["ideas"].append(
        {"title": title, "amount": amount, "amount_text": m(abs(amount)) if amount is not None else "", "text": text, "how": how, "kind": kind})
    ask = lambda area, q, doc, why: out["questions"].append({"area": area, "q": q, "doc": doc, "why": why})

    # ------------------------------------------------ cost of every 100 of sales
    service = g("cogs") is not None and g("employee") == g("cogs")
    for y in [x for x in act if g("revenue", x)]:
        r = g("revenue", y)
        da = g("da_is", y) if g("da_is", y) is not None else g("da", y)
        row = {"year": y}
        row["materials"] = 0 if g("employee", y) is not None and g("employee", y) == g("cogs", y) else z("cogs", y)
        row["people"], row["da"], row["finance"] = z("employee", y), z("da_is", y) or (da or 0) * (1 if g("total_expenses", y) else 0), z("interest_expense", y)
        inc = z("other_income", y) + z("interest_income", y)
        row["tax"], row["profit"] = z("tax", y), z("net_income", y)
        row["oneoff"] = z("exceptional", y)
        row["other"] = r + inc + z("exceptional", y) - sum(row[k] for k in ("materials", "people", "da", "finance", "tax", "profit"))
        row["income"] = inc
        if row["other"] >= -0.02 * r:
            out["cost"].append({k: (v if k == "year" else round(v / r * 100, 2)) for k, v in row.items()})
    names = {"materials": "materials and direct costs", "people": "staff cost", "other": "other expenses", "finance": "finance cost", "da": "depreciation"}
    c = {x["year"]: x for x in out["cost"]}
    if p and t in c and p in c:
        ups = sorted(((c[t][k] - c[p][k], k) for k in names), reverse=True)
        if ups[0][0] > 0.3:
            df, k = ups[0]
            idea(f"{names[k].capitalize()} took a bigger share of sales", df / 100 * rev,
                 f"Out of every 100 of sales, {names[k]} took {c[t][k]:.1f} this year against {c[p][k]:.1f} last year. At last year's share, profit before tax would have been about {m(df / 100 * rev)} higher.",
                 "Split this cost by its biggest items and compare each with last year.")
            ask("Costs", f"Why did {names[k]} rise from {c[p][k]:.1f}% to {c[t][k]:.1f}% of sales?", "Ledger break-up by month for both years", "Largest cost movement in the year")

    # ------------------------------------------------ working capital
    def days(k, base, y):
        v, b = g(k, y), g(base, y)
        return v / b * 365 if v is not None and b else None
    wc = {y: {"dso": days("receivables", "revenue", y), "dio": days("inventory", "cogs", y), "dpo": days("payables", "cogs", y)} for y in act if g("total_assets", y)}
    out["wc"] = wc
    W, WP = wc.get(t, {}), wc.get(p, {}) if p else {}
    day = lambda n: f"{n:.0f} day" + ("" if round(n) == 1 else "s")
    if W.get("dso"):
        one = rev / 365
        if WP.get("dso") and W["dso"] - WP["dso"] >= 2:
            amt = (W["dso"] - WP["dso"]) * one
            idea("Customers are paying later", amt, f"Customers now take about {day(W['dso'])} to pay, up from {day(WP['dso'])}. Going back to last year's level would bring in about {m(amt)} of cash, once.",
                 "Chase the oldest and largest bills first. Agree credit limits before new orders.")
            ask("Receivables", f"Collection slowed from {WP['dso']:.0f} to {W['dso']:.0f} days. Which customers are behind it?", "Receivables ageing and receipts after year-end", "Possible bad debts or early booking of sales")
        elif W["dso"] > 30:
            idea("Collect a little faster", 5 * one, f"Customers take about {day(W['dso'])} to pay. Each 5 days saved brings in about {m(5 * one)} of cash, once.", "Send bills the same day, and offer easy payment methods.", "option")
    if W.get("dio") and g("inventory") and g("inventory") > 0.01 * rev and not service:
        one = g("cogs") / 365
        if WP.get("dio") and W["dio"] - WP["dio"] >= 4:
            amt = (W["dio"] - WP["dio"]) * one
            idea("More money is sitting in stock", amt, f"Stock now covers about {day(W['dio'])} of sales at cost, up from {day(WP['dio'])}. Last year's level would free about {m(amt)}.",
                 "List items with no sale in 90 days. Cut their reorder levels or sell them off.")
            ask("Inventory", f"Stock rose from {WP['dio']:.0f} to {W['dio']:.0f} days. Is any of it slow-moving or damaged?", "Item-wise ageing and the year-end count sheets", "Stock may be valued above what it can sell for")
        elif W["dio"] > 45:
            idea("Run on leaner stock", 5 * one, f"Stock covers about {day(W['dio'])}. Each 5 days less frees about {m(5 * one)}, once.", "Set reorder levels for the 20 items that hold the most value.", "option")
    if W.get("dpo") and WP.get("dpo") and W["dpo"] - WP["dpo"] >= 10 and not service:
        ask("Payables", f"Suppliers are paid in {W['dpo']:.0f} days against {WP['dpo']:.0f} last year. Is cash tight or were terms changed?", "Payables ageing, with micro and small suppliers marked", "Interest and tax disallowance on late dues to micro and small suppliers")
    ca_, cl_ = g("total_current_assets"), g("total_current_liabilities")
    if ca_ is not None and cl_:
        if ca_ < cl_:
            idea("Short-term dues are larger than short-term assets", cl_ - ca_, f"Dues within a year are {m(cl_)} and assets that turn into cash within a year are {m(ca_)}. Long-term assets are partly paid for with short-term money.",
                 "Move part of the short-term borrowing into a term loan, or delay non-urgent capital spending.")
            ask("Liquidity", "How will dues of the next 12 months be paid?", "Month-wise cash flow forecast and sanction letters", "Going-concern review under SA 570")

    # ------------------------------------------------ margin, interest, returns, tax
    debt, ic = z("debt"), dv(ebit, g("interest_expense"))
    if debt and g("interest_expense") and debt > 0.03 * (ta or 0):
        rate = g("interest_expense") / ((debt + (g("debt", p) if p and g("debt", p) is not None else debt)) / 2)
        if 0.02 < rate < 0.3:
            idea("Cheaper borrowing", debt * 0.01, f"Finance costs are about {pc(rate)} of average borrowings. One percentage point less saves about {m(debt * 0.01)} a year.", "Show the bank the interest cover and ask for a rate review.", "option")
        if ic is not None and ic < 2.5:
            ask("Borrowings", f"Operating profit covers interest only {ic:.1f} times. Were all bank covenants met?", "Loan agreements and covenant certificates", "A breach can make a long-term loan payable at once")
    cashlike = z("cash") + z("securities")
    if ta and cashlike / ta > 0.25:
        idea("Large cash pile", cashlike, f"Cash and short-term investments are {m(cashlike)}, or {pc(cashlike / ta, 0)} of all assets.", "Compare what it earns with the return of the business, and plan its use.", "option")
    if eq and ebit is not None and eq + debt > 0:
        roce, wacc = ebit * (1 - ctx["shared"]["tax"]) / (eq + debt), ctx["wacc"]
        gap = roce - wacc
        idea("Return on the money invested", gap * (eq + debt), f"After tax, the business earns {pc(roce)} on the owners' and lenders' money. The assumed cost of that money is {pc(wacc)}, so it {'adds' if gap > 0 else 'loses'} about {m(abs(gap) * (eq + debt))} of value a year.",
             "Grow the lines that earn above the cost of money. Fix or exit those below it." if gap > 0 else "Look for assets that earn little: sell, lease out or use them better.", "good" if gap > 0 else "watch")
    dup = {}
    for y in act:
        a, b, e_ = dv(g("net_income", y), g("revenue", y)), dv(g("revenue", y), g("total_assets", y)), dv(g("total_assets", y), g("equity", y))
        if None not in (a, b, e_):
            dup[y] = {"margin": a, "turnover": b, "leverage": e_, "roe": a * b * e_}
    out["dupont"] = dup
    if p and ebit and g("ebit", p) and rev and g("revenue", p) and g("ebit", p) > 0 and ebit > 0:
        ds, de = rev / g("revenue", p) - 1, ebit / g("ebit", p) - 1
        if abs(ds) > 0.03 and ds > 0 > de:
            ask("Profit", f"Sales grew {pc(ds)} but operating profit fell {pc(-de)}. What changed?", "Segment results and price and cost changes", "Growth that does not reach profit")
    if g("exceptional"):
        ask("One-off items", f"Exceptional items changed profit by {m(g('exceptional'))}. What are they, and are they really one-off?", "Working and approval for each item", "Presentation under Schedule III and comparison with last year")
    if pbt and pbt > 0 and g("tax") is not None:
        etr = g("tax") / pbt
        if india and (etr < 0.20 or etr > 0.30):
            ask("Tax", f"Tax is {pc(etr)} of profit before tax. Many companies that chose the lower-rate option pay about 25.2%. What explains the gap?", "Tax rate reconciliation and the deferred tax working", "Errors in current or deferred tax")
    if pat and pat > 0 and g("cfo") is not None and g("cfo") < 0.7 * pat:
        ask("Cash", f"Cash from operations is {m(g('cfo'))} against a profit of {m(pat)}. Where did the profit go?", "Cash flow working papers and working-capital movement", "Profit that does not turn into cash")
    if g("other_income") and pbt and pbt > 0 and g("other_income") / pbt > 0.15:
        ask("Other income", f"Other income is {pc(g('other_income') / pbt, 0)} of profit before tax. Will it repeat next year?", "Break-up of other income", "Profit from outside the main business")
    if g("msme_payables"):
        ask("Micro and small suppliers", f"{m(g('msme_payables'))} was due to them at year-end. Which bills are older than 45 days?", "Udyam certificates and bill-wise ageing", "Interest, half-yearly MSME-1 return and income-tax disallowance")
    for f in ctx["flags"]:
        if f["severity"] == "HIGH":
            ask(f["area"], f"The report mentions: {f['meaning'].lower()}. What is the current position?", f["ca_step"] or "Related correspondence", f"Page {', '.join(map(str, f['pages'][:4]))}" + (f"; {f['ca_ref']}" if f["ca_ref"] else ""))
    moved = ctx.get("big_ratio_changes", [])
    if moved:
        names = "; ".join(f"{nm} {ch:+.0%}" for nm, ch in moved)
        ask("Schedule III ratios", f"These moved more than 25%: {names}. What is the business reason for each?", "Note on ratios", "Schedule III asks for an explanation above 25%. Drafts are in the SchIII_Ratios tab")

    # ------------------------------------------------ profit bridge, last year to this year
    if p and None not in (pat, g("net_income", p), rev, g("revenue", p)):
        da_ = lambda y: z("da_is", y) or (z("da", y) if g("total_expenses", y) else 0)
        main = {y: {"s": g("revenue", y), "m": 0 if g("employee", y) is not None and g("employee", y) == g("cogs", y) else z("cogs", y), "e": z("employee", y), "d": da_(y), "f": z("interest_expense", y),
                    "t": z("tax", y), "i": z("other_income", y) + z("interest_income", y)} for y in (p, t)}
        steps = [("Sales", main[t]["s"] - main[p]["s"])] + [(n, main[p][k] - main[t][k]) for n, k in (("Direct costs", "m"), ("Staff", "e"), ("Depreciation", "d"), ("Finance cost", "f"))]
        steps += [("Other income", main[t]["i"] - main[p]["i"]), ("Tax", main[p]["t"] - main[t]["t"])]
        if g("exceptional") or g("exceptional", p):
            steps.append(("One-off items", z("exceptional") - z("exceptional", p)))
        rest = pat - g("net_income", p) - sum(v for _, v in steps)
        steps = [(n, v) for n, v in steps if v] + [("Other costs", rest)]
        out["bridge"] = [{"name": f"Profit FY{p}", "v": g("net_income", p), "total": True}] + [{"name": n, "v": v} for n, v in steps] + [{"name": f"Profit FY{t}", "v": pat, "total": True}]

    if india:
        out["limits"] = limits(d, act, ctx)
    return out


def limits(d, act, ctx):
    k = TO_CRORE.get(ctx["unit"])
    if not k:
        return []
    t, listed = act[-1], bool(ctx.get("symbol"))
    c = lambda key: None if d.get(key, {}).get(t) is None else d[key][t] * k
    rev, nw, pat, cap, debt = c("revenue"), c("equity"), c("net_income"), c("share_capital"), c("debt")
    f = lambda x: "none shown" if x is None else f"\u20b9{group(x, True)} crore"
    over = lambda x, lim: x is not None and x >= lim
    rows = []

    def add(rule, law, limit, fig, hit, note, depends=False):
        rows.append({"rule": rule, "law": law, "limit": limit, "figure": fig, "note": note,
                     "result": "Check" if (hit and depends) or hit is None else ("Applies" if hit else "Does not apply")})

    add("CSR spending and committee", "Companies Act s.135", "Net worth \u20b9500 crore, turnover \u20b91,000 crore or net profit \u20b95 crore, in the previous year",
        f"Net worth {f(nw)}; turnover {f(rev)}; profit {f(pat)}", over(nw, 500) or over(rev, 1000) or over(pat, 5),
        "Spend is 2% of the average net profit (s.198) of three years. A 2026 Bill proposes raising the profit limit to \u20b910 crore; it was not law when this was checked.")
    add("Internal auditor", "Companies Act s.138", "Listed company, or turnover \u20b9200 crore, or bank loans above \u20b9100 crore, in the previous year", f"Turnover {f(rev)}; borrowings {f(debt)}",
        listed or over(rev, 200) or over(debt, 100.01), "Unlisted public companies also have capital and deposit limits.")
    add("Secretarial audit", "Companies Act s.204", "Listed company; or public company with capital \u20b950 crore or turnover \u20b9250 crore; or any company with bank loans of \u20b9100 crore", f"Turnover {f(rev)}; capital {f(cap)}; borrowings {f(debt)}",
        listed or over(rev, 250) or over(cap, 50) or over(debt, 100), "Listed companies file it under SEBI rules too.", depends=not listed and not over(debt, 100))
    add("Audit committee and independent directors", "Companies Act s.177, s.149", "Listed company; or public company with capital \u20b910 crore, turnover \u20b9100 crore or loans above \u20b950 crore", f"Turnover {f(rev)}; capital {f(cap)}; borrowings {f(debt)}",
        listed or over(rev, 100) or over(cap, 10) or over(debt, 50.01), "Applies to public companies, not to private ones.", depends=not listed)
    add("Woman director", "Companies Act s.149(1)", "Listed company; or public company with capital \u20b9100 crore or turnover \u20b9300 crore", f"Turnover {f(rev)}; capital {f(cap)}",
        listed or over(rev, 300) or over(cap, 100), "Applies to public companies, not to private ones.", depends=not listed)
    add("CARO 2020 report", "Companies Act s.143(11)", "All companies, except small ones and private companies within \u20b91 crore capital and reserves, \u20b91 crore loans and \u20b910 crore revenue", f"Net worth {f(nw)}; revenue {f(rev)}",
        listed or over(rev, 10) or over(nw, 1), "Banks, insurers, section 8 and one-person companies are outside it. Small companies are exempt too.", depends=not listed and not over(rev, 100))
    add("Small company benefits", "Companies Act s.2(85)", "Private company with capital up to \u20b910 crore and turnover up to \u20b9100 crore", f"Turnover {f(rev)}; capital {f(cap)}",
        not listed and rev is not None and rev <= 100 and (cap is None or cap <= 10), "Simpler filings. Not for public, holding or subsidiary companies.", depends=True)
    add("Ind AS", "Ind AS Rules 2015", "Listed on a main board, or net worth \u20b9250 crore", f"Net worth {f(nw)}", over(nw, 250) or (None if listed else False),
        "SME-board companies may stay on Accounting Standards. Group companies follow the parent.")
    add("XBRL filing", "Companies Act s.137", "Listed company and its Indian subsidiaries, capital \u20b95 crore, turnover \u20b9100 crore, or Ind AS company", f"Turnover {f(rev)}; capital {f(cap)}", listed or over(rev, 100) or over(cap, 5), "Banks, insurers, NBFCs and housing finance companies are outside it.")
    add("Income-tax audit", "Income-tax Act 2025 s.63 (earlier 44AB)", "Turnover above \u20b91 crore, or \u20b910 crore when cash is 5% or less of receipts and of payments", f"Turnover {f(rev)}", over(rev, 1),
        "Form 26 replaces Forms 3CA, 3CB and 3CD from tax year 2026-27.", depends=not over(rev, 10.01))
    add("GST reconciliation (GSTR-9C)", "CGST Rule 80", "Turnover above \u20b95 crore", f"Turnover {f(rev)}", over(rev, 5.01), "Match turnover in the accounts with the GST returns, PAN-wise.")
    return rows

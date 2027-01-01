"""
classify.py - put every extracted line into a category, derive missing lines,
and audit the result with hard arithmetic checks.

Step 1: rule dictionary (US GAAP + Ind AS / IFRS wording) - no AI needed.
Step 2: (optional) a small local LLM classifies only the lines the rules missed.
Step 3: derive missing totals, then run checks. Failing checks are reported.
"""
import json
import re

# category -> (statement, description, additive?)
CATS = {
    # income statement
    "revenue":          ("IS", "Total revenue / revenue from operations / net sales", False),
    "cogs":             ("IS", "Cost of revenue / cost of goods sold / materials consumed", True),
    "gross_profit":     ("IS", "Gross profit / gross margin", False),
    "rnd":              ("IS", "Research and development expense", False),
    "sga":              ("IS", "Selling, general and administrative expense", True),
    "employee":         ("IS", "Employee benefits / staff costs", False),
    "other_opex":       ("IS", "Other operating expenses", True),
    "total_opex":       ("IS", "Total operating expenses", False),
    "ebit":             ("IS", "Operating income / income from operations (EBIT)", False),
    "da_is":            ("IS", "Depreciation and amortisation shown on income statement", False),
    "interest_expense": ("IS", "Interest expense / finance costs", False),
    "interest_income":  ("IS", "Interest income", False),
    "other_income":     ("IS", "Other income / other non-operating income, net", True),
    "total_expenses":   ("IS", "Total expenses (Ind AS)", False),
    "pretax_pre_exc":   ("IS", "Profit before exceptional items and tax", False),
    "exceptional":      ("IS", "One-off (exceptional) items", False),
    "pretax":           ("IS", "Income before income taxes / profit before tax", False),
    "tax":              ("IS", "Income tax expense / total tax expense", False),
    "pat_continuing":   ("IS", "Profit after tax from continuing operations", False),
    "net_income":       ("IS", "Net income / profit for the year", False),
    "eps_basic":        ("IS", "Basic earnings per share", False),
    "eps_diluted":      ("IS", "Diluted earnings per share", False),
    "shares_basic":     ("IS", "Basic weighted average shares", False),
    "shares_diluted":   ("IS", "Diluted weighted average shares", False),
    # balance sheet
    "cash":             ("BS", "Cash and cash equivalents", False),
    "securities":       ("BS", "Marketable securities / current investments / other bank balances", True),
    "receivables":      ("BS", "Accounts receivable / trade receivables", True),
    "inventory":        ("BS", "Inventories", False),
    "ppe":              ("BS", "Property, plant and equipment, net", True),
    "total_current_assets": ("BS", "Total current assets", False),
    "total_assets":     ("BS", "Total assets", False),
    "payables":         ("BS", "Accounts payable / trade payables", True),
    "debt":             ("BS", "Borrowings / short-term + long-term debt", True),
    "st_debt":          ("BS", "Short-term / current borrowings (subset of debt)", True),
    "intangibles":      ("BS", "Goodwill and intangible assets", True),
    "retained_earnings": ("BS", "Retained earnings / reserves and surplus / other equity", True),
    "total_current_liabilities": ("BS", "Total current liabilities", False),
    "total_liabilities": ("BS", "Total liabilities", False),
    "equity":           ("BS", "Total shareholders' equity / total equity", False),
    "total_liab_equity": ("BS", "Total liabilities and equity", False),
    "share_capital":    ("BS", "Equity share capital", True),
    "nci":              ("BS", "Non-controlling interests", False),
    "lease_liab":       ("BS", "Lease liabilities", True),
    "dtl":              ("BS", "Deferred tax liabilities (net)", False),
    # cash flow
    "debt_repaid":      ("CF", "Repayment of long-term borrowings", True),
    "cf_net_income":    ("CF", "Net income at top of cash flow", False),
    "da":               ("CF", "Depreciation and amortization", True),
    "sbc":              ("CF", "Stock-based compensation", False),
    "cfo":              ("CF", "Net cash from operating activities", False),
    "capex":            ("CF", "Purchases of property, plant, equipment and intangibles", True),
    "cfi":              ("CF", "Net cash from investing activities", False),
    "dividends":        ("CF", "Dividends paid", True),
    "buybacks":         ("CF", "Repurchase of common stock", False),
    "cff":              ("CF", "Net cash from financing activities", False),
    "net_change_cash":  ("CF", "Net change in cash", False),
}

# ordered rules: (statement, regex, category). First match wins.
RULES = [
    # ---- IS
    ("IS", r"^(total\s+)?(net\s+)?revenues?(\s+from\s+operations)?(,?\s*net)?$|^net\s+sales$|^(total\s+)?sales$|^turnover$|^total\s+net\s+sales", "revenue"),
    ("IS", r"^cost\s+of\s+(revenues?|sales|goods\s+sold)", "cogs"),
    ("IS", r"^cost\s+of\s+materials\s+consumed|^(cost\s+of\s+)?(raw\s+)?materials?\s+consumed|^purchases?\s+of\s+(stock.in.trade|traded\s+goods|goods)|^cost\s+of\s+raw\s+materials|^cost\s+of\s+.{0,40}materials?\s+consumed|^(changes?|increase|decrease)\s+in\s+inventor", "cogs"),
    ("IS", r"^gross\s+(profit|margin)", "gross_profit"),
    ("IS", r"^research\s+(and|&)\s+development", "rnd"),
    ("IS", r"^(sales|selling),?\s+general\s+(and|&)\s+administrative|^selling\s+and\s+marketing|^general\s+and\s+administrative|^marketing", "sga"),
    ("IS", r"^employees?'?\s+(benefits?\s+|remuneration)?|^staff\s+costs?|^personnel", "employee"),
    ("IS", r"^total\s+operating\s+expenses|^total\s+costs\s+and\s+expenses", "total_opex"),
    ("IS", r"^(total\s+)?operating\s+(income|profit)(?!\s+before)|^income\s+from\s+operations|^operating\s+loss", "ebit"),
    ("IS", r"^depreciation|^amorti[sz]ation", "da_is"),
    ("IS", r"^interest\s+expense|^finance\s+costs?", "interest_expense"),
    ("IS", r"^interest\s+income", "interest_income"),
    ("IS", r"^other\s+(income|expense(?!s)|gains)|^other,?\s+net$|^total\s+other\s+income", "other_income"),
    ("IS", r"^total\s+expenses", "total_expenses"),
    ("IS", r"^other\s+expenses|^other\s+operating\s+expenses|^acquisition.termination\s+cost", "other_opex"),
    ("IS", r"^(income|profit|earnings)\s+(before|from\s+continuing\s+operations\s+before)\s+(income\s+)?tax|^profit\s+before\s+tax(?!.*from\s+discontinued)", "pretax"),
    ("IS", r"^(net\s+)?profit\s+before\s+(exceptional|extra)", "pretax_pre_exc"),
    ("IS", r"^(total\s+)?(income\s+)?tax\s+(expense|provision)(?!.*discontinued)|^provision\s+for\s+income\s+tax|^income\s+tax\s+expense", "tax"),
    ("IS", r"^profit\s+(after\s+tax\s+)?(for\s+the\s+(year|period)\s+)?from\s+continuing\s+(operations\s+)?(and|&)\s+discontinued", "net_income"),
    ("IS", r"^profit\s+(after\s+tax\s+)?(for\s+the\s+(year|period)\s+)?from\s+continuing\s+operations$", "pat_continuing"),
    ("IS", r"^net\s+(income|profit|earnings)$|^(net\s+)?profit\s+after\s+tax$|^profit\s+for\s+the\s+(year|period)$|^net\s+income\s+attributable\s+to", "net_income"),
    # ---- BS
    ("BS", r"^cash\s+and\s+cash\s+equivalents$", "cash"),
    ("BS", r"^marketable\s+securities|^short.term\s+investments|^current\s+investments|^bank\s+balances\s+other", "securities"),
    ("BS", r"^(accounts|trade)\s+receivables?", "receivables"),
    ("BS", r"^inventor(y|ies)$", "inventory"),
    ("BS", r"^cash\s+and\s+bank\s+balances", "cash"),
    ("BS", r"total\s+outstanding\s+dues\s+(of|to)|dues?\s+(of|to)\s+(micro|other\s+than|creditors\s+other)|^(micro|creditors\s+other\s+than)", "payables"),
    ("BS", r"^(equity\s+)?share\s+capital", "share_capital"),
    ("BS", r"^non.controlling\s+interests?", "nci"),
    ("BS", r"^(non.current\s+|current\s+)?lease\s+liabilit", "lease_liab"),
    ("BS", r"^deferred\s+tax\s+liabilit", "dtl"),
    ("BS", r"^property(,|\s+and)\s+(plant\s+and\s+)?equipment|^property,?\s+plant", "ppe"),
    ("BS", r"^total\s+current\s+assets", "total_current_assets"),
    ("BS", r"^total\s+assets", "total_assets"),
    ("BS", r"^(accounts|trade)\s+payables?", "payables"),
    ("BS", r"^(short|long).term\s+debt|^borrowings$|^current\s+portion\s+of\s+long.term\s+debt|^notes\s+payable|^long.term\s+borrowings|^short.term\s+borrowings|^commercial\s+paper", "debt"),
    ("BS", r"^total\s+current\s+liabilities", "total_current_liabilities"),
    ("BS", r"^goodwill|^intangible\s+assets|^other\s+intangible", "intangibles"),
    ("BS", r"^retained\s+earnings|^reserves\s+and\s+surplus|^other\s+equity$|^accumulated\s+(deficit|earnings)", "retained_earnings"),
    ("BS", r"^total\s+(outside\s+)?liabilit(y|ies)$", "total_liabilities"),
    ("BS", r"^total\s+shareholders'?\s+funds|^total\s+(shareholders|stockholders|share\s?holders)['’]?\s+equity$|^total\s+equity$", "equity"),
    ("BS", r"^total\s+liabilities\s+(and|&)\s+(shareholders['’]?\s+|stockholders['’]?\s+)?equity|^total\s+equity\s+and\s+liabilities", "total_liab_equity"),
    # ---- CF
    ("CF", r"^net\s+(income|profit)$|^profit\s+for\s+the\s+(year|period)", "cf_net_income"),
    ("CF", r"^depreciation|^amorti[sz]ation", "da"),
    ("CF", r"^repayments?\s+(of|towards)\s+(long|non|term|borrow|loan)", "debt_repaid"),
    ("CF", r"^stock.based\s+compensation|^share.based\s+(compensation|payment)", "sbc"),
    ("CF", r"^net\s+cash\s+(provided\s+by|from|generated\s+from|used\s+in|\(used\s+in\)\s+from)?\s*\(?(used\s+in\)?\s*)?operating\s+activities|^net\s+cash\s+.*operating", "cfo"),
    ("CF", r"^(capital\s+)?expenditure\s+on\s+(property|ppe|fixed)", "capex"),
    ("CF", r"^(payments?\s+for\s+)?(purchases?|acquisition)\s+(related\s+to\s+|of\s+)?property|^(purchases?|acquisition|additions?)\s+(of|to)\s+(fixed\s+assets|ppe|capital)|^capital\s+expenditure|^acquisition\s+of\s+property|^purchase\s+of\s+property", "capex"),
    ("CF", r"^net\s+cash\s+.*investing", "cfi"),
    ("CF", r"^(final\s+|interim\s+|equity\s+)?dividends?\s+paid|^payment\s+of\s+dividends?", "dividends"),
    ("CF", r"^(payments?\s+related\s+to\s+)?repurchases?\s+of\s+(common\s+)?stock|^buy.?back", "buybacks"),
    ("CF", r"^net\s+cash\s+.*financing", "cff"),
    ("CF", r"^(net\s+)?(change|increase|decrease|increase\s*\(decrease\))\s+in\s+cash|^net\s+(increase|decrease)", "net_change_cash"),
]

# labels we know we can ignore (sub-totals / per-share headers etc.)
IGNORE = [r"^basic$", r"^diluted$", r"^total$", r"^weighted", r"^net income per share", r"^comprehensive"]


def _norm(label):
    l = label.lower().replace("’", "'").replace("&", "and")
    l = re.sub(r"\(note\s*\d+\)|\bnote\s*\d+\b", "", l)
    l = re.sub(r"\s*/?\s*\(\s*(loss|profit|deficit|used in|decrease|increase)\s*\)\s*/?\s*", " ", l)   # Profit/(Loss) -> Profit
    l = re.sub(r"(profit|loss)\s*/\s*loss\b", r"\1", l)
    l = re.sub(r"^[a-z]\s+(?=profit|total|revenue|tax\b|income|loss)", "", l)
    while re.search(r".\s*\([^()]*\)$", l):
        l = re.sub(r"\s*\([^()]*\)$", "", l)                 # trailing notes: (PBT), (A+B), (Refer note 5)
    l = re.sub(r"\s*\((?:[ivx\d]+\s*[-+/to]+\s*)+[ivx\d]+\)", "", l)              # (III-IV), (1+2)
    l = re.sub(r"\s*\((a|b|c|net|refer.*|see.*|net of .*|in (rs|₹|inr).*)\)$", "", l)
    l = re.sub(r"^\s*(\(?[ivx]{1,5}[\).]\s*|[ivx]{1,5}\s+(?=[a-z])|\(?[a-z0-9][\).]\s*|[-\u2013\u2022]\s*)+", "", l)  # I., (a), -
    l = re.sub(r"\s+", " ", l).strip(" :,.-")
    return l


USER_LABELS = {}


def load_user_labels(path):
    """my_labels.csv:  label text,category   (exact label, case-insensitive). Lets anyone teach new wording."""
    import csv
    import os
    USER_LABELS.clear()
    if not os.path.exists(path):
        return 0
    with open(path, encoding="utf-8-sig") as f:
        for row in csv.reader(f):
            if len(row) >= 2 and row[0].strip() and not row[0].startswith("#") and row[1].strip() in CATS:
                USER_LABELS[_norm(row[0])] = row[1].strip()
    return len(USER_LABELS)


def rule_classify(stmt, item):
    lab = _norm(item["label"])
    if lab in USER_LABELS and CATS[USER_LABELS[lab]][0] == stmt:
        return USER_LABELS[lab]
    sec = _norm(item.get("section", ""))
    if stmt == "IS" and re.match(r"basic\s+and\s+diluted|(basic|diluted)\s+(earnings|eps|\()", lab):
        return "eps_basic" if re.match(r"basic(?!\s+and)", lab) else "eps_diluted"
    if stmt == "BS" and lab in ("billed", "unbilled") and item.get("major") == "ca":      # IT companies split receivables
        return "receivables"
    if stmt == "BS" and re.fullmatch(r"investments?", lab) and item.get("major") == "ca":
        return "securities"
    if stmt == "BS" and re.fullmatch(r"total|grand total", lab):            # Schedule III Division I has two bare "TOTAL" rows
        return "total_assets" if item.get("major") in ("ca", "nca") else ("total_liab_equity" if item.get("major") else None)
    if stmt == "IS" and lab in ("basic", "diluted"):
        nums = [abs(v) for v in item["values"].values() if v]
        if nums and "weighted" not in sec and max(nums) < 5000 and any(abs(v - round(v)) > 1e-9 for v in nums):
            return "eps_" + lab
        if "share" in sec and ("weighted" in sec or "shares" in sec and "per" not in sec):
            return "shares_" + lab
        vals = list(item["values"].values())
        if vals and max(abs(v) for v in vals) < 1000 and any(abs(v - round(v)) > 1e-9 for v in vals):
            return "eps_" + lab
        if vals and max(abs(v) for v in vals) >= 1000:
            return "shares_" + lab
        return "eps_" + lab
    if stmt == "IS" and re.search(r"earnings per (equity )?share", lab):
        return "eps_diluted" if "dilut" in lab else ("eps_basic" if "basic" in lab else None)
    for st, rx, cat in RULES:
        if st == stmt and re.search(rx, lab):
            return cat
    return None


# ----------------------------------------------------------------- LLM helper
# Lines worth asking the AI about when the rules found nothing. Totals are never on this list: code must find those.
AI_CATS = ["interest_expense", "tax", "receivables", "payables", "ppe", "capex", "da"]


def llm_classify(unknown, stmt, cfg, log, cats=None):
    """Ask the LLM to label only the lines the rules could not place."""
    from ai import chat_json
    if not unknown:
        return {}
    cats = cats or [c for c, v in CATS.items() if v[0] == stmt]
    desc = "; ".join(f"{c} = {CATS[c][1]}" for c in cats)
    out = {}
    for start in range(0, len(unknown), 40):          # small batches suit small models
        chunk = unknown[start:start + 40]
        lines = "\n".join(f"{i}. {u['label']}  (section: {u.get('section','')})" for i, u in enumerate(chunk))
        prompt = ("Map financial statement line items to categories.\n"
                  f"Statement: {stmt}. Allowed: {desc}; ignore.\n"
                  "Use 'ignore' for sub-components, other subtotals, or if unsure.\n"
                  'Format: {"0": "category", "1": "ignore"}\n\nLines:\n' + lines)
        data = chat_json(cfg, prompt, log, step=f"Labelling unusual {stmt} lines") or {}
        for k, v in data.items():
            if str(k).isdigit() and int(k) < len(chunk) and v in cats:
                out[start + int(k)] = v
    log(f"  AI labelled {len(out)} of {len(unknown)} unmatched {stmt} lines")
    return out


# ----------------------------------------------------------------- mapping
def _finish_bs(data, src, parsed):
    """Balance-sheet clean-up: MSME creditors, double-counted payables, current totals that are not printed."""
    items, years = parsed["items"], parsed["years"]
    dues = [it for it in items if it.get("category", "").startswith("payables") and re.search(r"\bdues?\b|micro|creditors", _norm(it["label"]))]
    head = [it for it in items if it.get("category", "").startswith("payables") and it not in dues]
    if dues and head:
        for y in years:
            if close(sum(i["values"].get(y, 0) for i in head), sum(i["values"].get(y, 0) for i in dues)):
                data["payables"][y] = sum(i["values"].get(y, 0) for i in dues)      # header repeats the split
    for it in dues:
        lab = _norm(it["label"])
        if "micro" in lab and "other than" not in lab:
            d = data.setdefault("msme_payables", {})
            for y, v in it["values"].items():
                d[y] = d.get(y, 0.0) + v
            src.setdefault("msme_payables", []).append(f"p.{it['page']} '{it['label'][:50]}'")
    end = next((n for n, it in enumerate(items) if it.get("category", "").startswith("total_liab_equity") and it.get("major") == "cl"), None)
    after = items[end + 1:] if end is not None else []
    for it in after if not any(i.get("major") in ("ca", "nca") for i in after) else []:
        it["major"] = ""                                     # page footers after the last total
    is_total = lambda it: re.match(r"(sub.?)?total(?!\s+outstanding)|\W*[a-z]?\W*$", _norm(it["label"]))
    for key, sec, other in (("total_current_assets", "ca", "nca"), ("total_current_liabilities", "cl", "ncl")):
        if key in data:
            continue
        for y in years:
            part = lambda s: sum(i["values"].get(y, 0) for i in items if i.get("major") == s and not is_total(i))
            whole = data.get("total_assets" if sec == "ca" else "total_liab_equity", {}).get(y)
            rest = part(other) + (part("equity") if sec == "cl" else 0)
            if whole and part(sec) and close(part(sec) + rest, whole):       # accept only if the whole sheet adds up
                data.setdefault(key, {})[y] = part(sec)
                src.setdefault(key, []).append(f"sum of the {'current assets' if sec == 'ca' else 'current liabilities'} lines")


def map_statement(stmt, parsed, ai_cfg, log):
    data, src = _map_statement(stmt, parsed, ai_cfg, log)
    if stmt == "IS":                       # EPS for the whole company, not only its continuing operations
        for it in parsed["items"]:
            cat = it.get("category", "")
            if cat.startswith("eps_") and "discontinued" in it.get("section", "").lower() and " continuing" in it["section"].lower():
                data[cat.split()[0]] = dict(it["values"])
    if stmt == "BS":
        _finish_bs(data, src, parsed)
    return data, src


def _map_statement(stmt, parsed, ai_cfg, log):
    data, src, unknown = {}, {}, []
    seen_first = set()
    for it in parsed["items"]:
        it["category"] = ""
        if it.get("force") == "ignore":
            it["category"] = "ignore (AI)"
            continue
        cat = it.get("force") or rule_classify(stmt, it)
        if any(re.search(p, _norm(it["label"])) for p in IGNORE) and cat is None:
            it["category"] = "ignore"
            continue
        if cat is None:
            unknown.append(it)
            it["category"] = ""
            continue
        _put(data, src, cat, it, seen_first)
    if ai_cfg.get("enabled") and unknown:
        gaps = [c for c in ai_cfg.get("gap_cats", AI_CATS) if CATS[c][0] == stmt and c not in data]
        ai = llm_classify(unknown, stmt, ai_cfg, log, gaps) if gaps else {}
        for i, cat in ai.items():
            unknown[i]["force"] = cat
            _put(data, src, cat, unknown[i], seen_first)
            unknown[i]["category"] = cat + " (AI)"
    return data, src


def _put(data, src, cat, it, seen_first):
    if cat == "debt":
        lab, sec = _norm(it["label"]), _norm(it.get("section", ""))
        if re.search(r"short.term|current\s+portion|commercial\s+paper", lab) or (
                re.search(r"^borrowings$", lab) and (it.get("major") == "cl" if it.get("major") else re.search(r"current\s+liabilit", sec) and "non" not in sec)):
            d = data.setdefault("st_debt", {})
            for y, v in it["values"].items():
                d[y] = d.get(y, 0.0) + v
            src.setdefault("st_debt", []).append(f"p.{it['page']} '{it['label'][:50]}'")

    if cat == "cogs" and re.search(r"material|purchase", _norm(it["label"])):
        d = data.setdefault("purchases", {})
        for y, v in it["values"].items():
            d[y] = d.get(y, 0.0) + v
        src.setdefault("purchases", []).append(f"p.{it['page']} '{it['label'][:50]}'")

    additive = CATS[cat][2]
    it["category"] = cat + (" (AI)" if it.get("force") else "")
    if cat in seen_first and not additive:
        return  # keep first occurrence of a total
    seen_first.add(cat)
    d = data.setdefault(cat, {})
    for y, v in it["values"].items():
        d[y] = d.get(y, 0.0) + v if additive else v
    src.setdefault(cat, []).append(f"p.{it['page']} '{it['label'][:50]}'")


# ----------------------------------------------------------------- derive + audit
def _g(d, k, y):
    return d.get(k, {}).get(y)


def derive(d, years, log):
    """Fill gaps with standard identities; mark them as derived."""
    derived = []
    pos = lambda x: abs(x) if x is not None else None
    for y in years:
        if _g(d, "pretax", y) is None and _g(d, "pretax_pre_exc", y) is not None:
            d.setdefault("pretax", {})[y] = d["pretax_pre_exc"][y]; derived.append(f"pretax {y}")
        if _g(d, "total_assets", y) is None and _g(d, "total_liab_equity", y) is not None:
            d.setdefault("total_assets", {})[y] = d["total_liab_equity"][y]; derived.append(f"total_assets {y}")
        if _g(d, "equity", y) is None and _g(d, "share_capital", y) is not None and _g(d, "retained_earnings", y) is not None:
            d.setdefault("equity", {})[y] = d["share_capital"][y] + d["retained_earnings"][y] + (_g(d, "nci", y) or 0)
            derived.append(f"equity {y}")
        if _g(d, "cogs", y) is None and _g(d, "gross_profit", y) is None and _g(d, "employee", y) is not None:
            d.setdefault("cogs", {})[y] = d["employee"][y]       # service company: people are the cost of delivery
            derived.append(f"cogs {y}")
        rev, cogs, gp = _g(d, "revenue", y), _g(d, "cogs", y), _g(d, "gross_profit", y)
        if cogs is not None and cogs < 0:
            d["cogs"][y] = cogs = -cogs
        if gp is None and rev is not None and cogs is not None:
            d.setdefault("gross_profit", {})[y] = rev - cogs; derived.append(f"gross_profit {y}")
        if cogs is None and rev is not None and gp is not None:
            d.setdefault("cogs", {})[y] = rev - gp; derived.append(f"cogs {y}")
        # Ind AS style: no EBIT line -> EBIT = PBT + finance costs - other income
        if _g(d, "ebit", y) is None and _g(d, "pretax", y) is not None:
            fin = pos(_g(d, "interest_expense", y)) or 0
            oth = (_g(d, "other_income", y) or 0) + (_g(d, "interest_income", y) or 0)
            d.setdefault("ebit", {})[y] = (d["pretax_pre_exc"][y] if _g(d, "pretax_pre_exc", y) is not None else d["pretax"][y]) + fin - oth; derived.append(f"ebit {y}")
        if None not in (_g(d, "pretax", y), _g(d, "pretax_pre_exc", y)) and abs(d["pretax_pre_exc"][y] - d["pretax"][y]) > 0.005 * abs(d["pretax"][y]):
            d.setdefault("exceptional", {})[y] = d["pretax"][y] - d["pretax_pre_exc"][y]; derived.append(f"exceptional {y}")
        if _g(d, "tax", y) is None and None not in (_g(d, "pretax", y), _g(d, "pat_continuing", y)):
            d.setdefault("tax", {})[y] = d["pretax"][y] - d["pat_continuing"][y]; derived.append(f"tax {y}")
        if _g(d, "tax", y) is None and _g(d, "pretax", y) is not None and _g(d, "net_income", y) is not None:
            d.setdefault("tax", {})[y] = d["pretax"][y] - d["net_income"][y]; derived.append(f"tax {y}")
        if _g(d, "total_liabilities", y) is None:
            tle, eq = _g(d, "total_liab_equity", y), _g(d, "equity", y)
            if tle is not None and eq is not None:
                d.setdefault("total_liabilities", {})[y] = tle - eq; derived.append(f"total_liabilities {y}")
        if _g(d, "da", y) is None and _g(d, "da_is", y) is not None:
            d.setdefault("da", {})[y] = d["da_is"][y]; derived.append(f"da {y}")
        for k in ("capex", "dividends", "da", "tax", "interest_expense", "rnd", "sga", "buybacks", "debt_repaid"):
            if _g(d, k, y) is not None:
                d[k][y] = abs(d[k][y])  # store costs / outflows as positive magnitudes
    if derived:
        log(f"  derived: {', '.join(derived[:12])}{' ...' if len(derived) > 12 else ''}")
    return derived


def close(a, b, tol_pct=0.005):
    return abs(a - b) <= max(1.5, tol_pct * max(abs(a), abs(b)))


def audit(d, years, stmt=None):
    """Return list of (check, year, status, detail)."""
    res = []

    def chk(name, y, lhs, rhs):
        if lhs is None or rhs is None:
            res.append((name, y, "SKIP", "line missing"))
        else:
            ok = close(lhs, rhs)
            res.append((name, y, "PASS" if ok else "FAIL", f"{lhs:,.2f} vs {rhs:,.2f}"))

    for y in years:
        g = lambda k: _g(d, k, y)
        if g("revenue") is not None and g("cogs") is not None and g("gross_profit") is not None:
            chk("Revenue - COGS = Gross profit", y, g("revenue") - g("cogs"), g("gross_profit"))
        if g("pretax") is not None and g("tax") is not None:
            chk("Pretax - Tax = Net income", y, g("pretax") - g("tax"),
                g("pat_continuing") if g("pat_continuing") is not None else g("net_income"))
        if g("total_opex") is not None and g("gross_profit") is not None:
            chk("Gross profit - Opex = EBIT", y, g("gross_profit") - g("total_opex"), g("ebit"))
        if g("total_assets") is not None:
            if g("total_liabilities") is not None and g("equity") is not None:
                chk("Assets = Liabilities + Equity", y, g("total_assets"), g("total_liabilities") + g("equity"))
            elif g("total_liab_equity") is not None:
                chk("Assets = Total L&E", y, g("total_assets"), g("total_liab_equity"))
        if None not in (g("cfo"), g("cfi"), g("cff"), g("net_change_cash")):
            # FX effects can make this slightly off, so it is a soft check
            chk("CFO + CFI + CFF = change in cash", y, g("cfo") + g("cfi") + g("cff"), g("net_change_cash"))
        if g("cf_net_income") is not None and g("net_income") is not None:
            chk("Cash-flow net income = IS net income", y, g("cf_net_income"), g("net_income"))
    keys = {"IS": ("revenue", "net_income"), "BS": ("total_assets", "equity", "cash"), "CF": ("cfo",)}
    latest = max(years) if years else None
    for st, ks in keys.items():
        if stmt and st != stmt:
            continue
        for y in years:
            # a statement is "expected" in a year if it is the latest year or any of its lines exist
            expected = y == latest or any(_g(d, k, y) is not None for k in ks)
            for k in ks:
                if expected and _g(d, k, y) is None:
                    res.append((f"Key line present: {k}", y, "FAIL", "not found"))
    return res


def score_audit(res):
    return sum(1 for r in res if r[2] == "PASS") - 2 * sum(1 for r in res if r[2] == "FAIL")

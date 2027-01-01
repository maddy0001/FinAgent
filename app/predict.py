"""
predict.py - what may happen next, learnt from real companies. Plain Python, no data science packages needed on the PC.

The numbers in app/data come from research/3_build_model.py:
  model.json      weights of three small models, and how they did on years and companies they had not seen
  companies.bin   22,000 rows "company in a year, and what happened in the next year" (ratios only, no names)
  peers.json      percentiles of ratios of about 400 large Indian listed companies, by sector

What is left out on purpose: "operating profit will fall" scored 0.56 to 0.58, where 0.50 is a coin toss. So it is never shown.
"""
import json
import math
import random
import re
import struct
import zlib
from functools import lru_cache
from pathlib import Path

DATA = Path(__file__).resolve().parent / "data"
ROW = struct.Struct("<9b2h")
PEERS = [("growth", "Sales growth", "pct", 1), ("margin", "Operating margin", "pct", 1), ("margin_change", "Change in margin", "pts", 1), ("roe", "Return on equity", "pct", 1), ("cash_share", "Cash from operations as a share of profit", "pct", 1),
         ("liabilities", "Assets funded by loans and dues", "pct", -1), ("current_ratio", "Current ratio", "x", 0), ("days_in", "Days customers take to pay", "days", -1), ("days_stock", "Days of stock", "days", -1), ("turnover", "Sales for each rupee of assets", "x", 1)]


@lru_cache(maxsize=None)
def model():
    return json.loads((DATA / "model.json").read_text(encoding="utf-8"))


@lru_cache(maxsize=None)
def rows():
    return list(ROW.iter_unpack(zlib.decompress((DATA / "companies.bin").read_bytes())))


@lru_cache(maxsize=None)
def peers():
    return json.loads((DATA / "peers.json").read_text(encoding="utf-8"))


def ratios(d, t):
    """The nine ratios the models use, and a few more for the sector comparison. None when a figure is missing."""
    p = t - 1
    g = lambda k, y=t: d.get(k, {}).get(y)
    dv = lambda a, b: a / b if a is not None and b not in (None, 0) else None
    less = lambda a, b: a - b if a is not None and b is not None else None
    rev, ta, pat, eq = g("revenue"), g("total_assets"), g("net_income"), g("equity")
    gr = lambda k: less(dv(g(k), g(k, p)), 1)
    m = dv(g("ebit"), rev)
    return {"growth": gr("revenue"), "margin": m, "margin_change": less(m, dv(g("ebit", p), g("revenue", p))), "turnover": dv(rev, ta), "liabilities": dv(less(ta, eq), ta), "cash_return": dv(g("cfo"), ta),
            "accruals": dv(less(pat, g("cfo")), ta), "current_ratio": dv(g("total_current_assets"), g("total_current_liabilities")), "asset_growth": gr("total_assets"),
            "roe": dv(pat, eq) if eq and eq > 0 else None, "cash_share": dv(g("cfo"), pat) if pat and pat > 0 else None, "days_in": (dv(g("receivables"), rev) or 0) * 365 or None, "days_stock": (dv(g("inventory"), rev) or 0) * 365 or None}


def scaled(x, M):
    out = []
    for f, mid, sp, lo, hi in zip(M["features"], M["middle"], M["spread"], M["low"], M["high"]):
        out.append(max(-4.0, min(4.0, (max(lo, min(hi, x[f])) - mid) / sp)))
    return out


def quantile(sorted_values, q):
    i = q * (len(sorted_values) - 1)
    a = int(i)
    b = min(a + 1, len(sorted_values) - 1)
    return sorted_values[a] + (sorted_values[b] - sorted_values[a]) * (i - a)


def band(values, widen):
    """Low, lower half, middle, upper half, high. 8 of 10 real results fell between low and high in the test."""
    s = sorted(values)
    m = quantile(s, .5)
    return [m + (quantile(s, q) - m) * widen for q in (.1, .25, .5, .75, .9)]


def phrase(f, v):
    """One reason in plain words, or '' when the ratio is hard to explain."""
    up = v >= 0
    return {"growth": f"sales {'grew' if up else 'fell'} {abs(v):.0%}", "margin": f"operating margin is {v:.1%}", "margin_change": f"margin {'rose' if up else 'fell'} {abs(v) * 100:.1f} points", "turnover": f"sales are {v:.1f} times its assets",
            "liabilities": f"loans and dues fund {v:.0%} of assets", "cash_return": f"operations {'brought in' if up else 'used'} cash equal to {abs(v):.0%} of assets", "current_ratio": f"current ratio is {v:.1f}",
            "asset_growth": f"assets {'grew' if up else 'shrank'} {abs(v):.0%}"}.get(f, "")


def build(d, t, india, financial_co=False, symbol="", company=""):
    """Everything the Predictions section shows, or the reason why there is none."""
    out = {"why_not": "", "risks": [], "range": None, "peers": compare(ratios(d, t), symbol, company) if india and not financial_co else None}
    M, x = model(), ratios(d, t)
    if financial_co:
        out["why_not"] = "Banks, NBFCs and insurers work differently, and the models were not trained on them."
        return out
    names = {"growth": "last year's sales", "margin": "operating profit", "margin_change": "last year's operating profit", "turnover": "total assets", "liabilities": "net worth", "cash_return": "cash from operations",
             "accruals": "cash from operations", "current_ratio": "current assets and current liabilities", "asset_growth": "last year's total assets"}
    missing = list(dict.fromkeys(names[f] for f in M["features"] if x[f] is None))
    if missing:
        out["why_not"] = "These figures were not found in the report: " + ", ".join(missing) + "."
        return out
    if not (-.6 <= x["growth"] <= 1.5 and -.3 <= x["margin"] <= .7):
        out["why_not"] = "This year is too unusual (sales or margin far outside the normal range), so past companies are no guide."
        return out
    z = scaled(x, M)

    # ---- chances
    now = {"rev": d["revenue"][t], "ni": d.get("net_income", {}).get(t) or 0, "cfo": d.get("cfo", {}).get(t) or 0}
    for key, r in M["risks"].items():
        if now[r["needs"]] <= 0:
            continue                                            # it has already happened this year
        parts = sorted(((w * v, f) for w, v, f in zip(r["weights"], z, M["features"])), reverse=True)
        p = 1 / (1 + math.exp(-r["start"] - sum(c for c, _ in parts)))
        times = p / r["usual"]
        out["risks"].append({"key": key, "label": r["label"], "p": round(p, 3), "usual": r["usual"], "times": round(times, 2), "level": "high" if times >= 1.5 else "low" if times <= .67 else "usual",
                             "up": [w for c, f in parts if c > .1 and (w := phrase(f, x[f]).replace("brought in cash equal to", "brought in only cash equal to" if x[f] < .1 else "brought in cash equal to"))][:2], "down": [w for c, f in reversed(parts) if c < -.1 and (w := phrase(f, x[f]))][:2], "auc_us": r["auc_us"], "auc_india": r["auc_india"]})

    # ---- what happened next to the most similar companies
    a = [round(v * 31) for v in z]
    a0, a1, a2, a3, a4, a5, a6, a7, a8 = a
    dist = sorted((((b0 - a0) ** 2 + (b1 - a1) ** 2 + (b2 - a2) ** 2 + (b3 - a3) ** 2 + (b4 - a4) ** 2 + (b5 - a5) ** 2 + (b6 - a6) ** 2 + (b7 - a7) ** 2 + (b8 - a8) ** 2), g, m)
                  for b0, b1, b2, b3, b4, b5, b6, b7, b8, g, m in rows())[:M["k"]]
    shift = M["india_shift"] if india else 0
    G, C = [g / 10000 + shift for _, g, _ in dist], [m / 10000 for _, _, m in dist]
    rev, ebit, W = d["revenue"][t], d["ebit"][t], M["widen"]
    rnd = random.Random(7)                                      # fixed start: the same report always gives the same answer
    everyone = [r[9] / 10000 + shift for r in rows()]
    draws = [[1 + rnd.choice(G)] for _ in range(4000)]
    for row in draws:
        for _ in range(2):
            row.append(row[-1] * (1 + rnd.choice(everyone)))
    profit = [rev * (1 + g) * (x["margin"] + c) for g, c in zip(G, C)]
    edges = [-.4 + .05 * i for i in range(21)]
    hist = [0] * 20
    for g in G:
        hist[max(0, min(19, int((g + .4) / .05)))] += 1
    interest = d.get("interest_expense", {}).get(t)
    res = M["results"]["growth"]["india_2026" if india else "us"]
    out["range"] = {"sales": [[round(rev * v, 2) for v in band([r[k] for r in draws], W)] for k in range(3)], "growth": [round(v, 4) for v in band(G, W)], "profit": [round(v, 2) for v in band(profit, W)], "hist": hist, "edges": [round(e, 2) for e in edges],
                    "n": len(G), "grew": sum(g > 0 for g in G), "shift": round(M["india_shift"] * 100) if india else 0, "uncovered": round(sum(v < interest for v in profit) / len(profit), 3) if interest and interest > 0 and ebit > interest else None, "test": res}
    out["tested"] = {k: M["results"][k] for k in ("rows", "companies", "india_companies", "test", "three_years")}
    return out


def place(v, at, q):
    """Percentile of v, read off the stored percentiles."""
    if v <= q[0]:
        return at[0] // 2
    if v >= q[-1]:
        return (at[-1] + 100) // 2
    for i in range(len(q) - 1):
        if q[i] <= v <= q[i + 1]:
            return round(at[i] + (at[i + 1] - at[i]) * ((v - q[i]) / (q[i + 1] - q[i]) if q[i + 1] > q[i] else .5))
    return 50


def sector_of(symbol, company):
    P = peers()
    clean = lambda s: re.sub(r"\b(limited|ltd)\b\.?|[^a-z0-9]", "", s.lower())
    s = symbol if symbol in P["symbols"] else next((v for n, v in P["names"].items() if clean(n) == clean(company)), "")
    sec = P["symbols"].get(s, "")
    return sec if sec in P["sectors"] else ""


def compare(x, symbol, company):
    P = peers()
    out = {"sector": sector_of(symbol, company) or "All sectors", "tables": {}}
    for name, t in P["sectors"].items():
        rows_ = []
        for key, label, kind, good in PEERS:
            if key in t and x.get(key) is not None:
                rows_.append({"key": key, "label": label, "kind": kind, "good": good, "v": round(x[key], 4), "q": t[key], "at": place(x[key], P["at"], t[key])})
        out["tables"][name] = {"n": t["n"], "rows": rows_}
    return out


def market_view(price, value_at):
    """The yearly change in growth, against the base case, that makes the calculated value equal the share price."""
    lo, hi = -.30, .40
    a, b = value_at(lo), value_at(hi)
    if a is None or b is None or not a < price < b:
        return None
    for _ in range(40):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if value_at(mid) < price else (lo, mid)
    return (lo + hi) / 2

"""
ask.py - finds the passages of a report that match a question (no AI needed), for "Find / Ask the report".
"""
import math
import re
from collections import Counter

STOP = set("a an and are as at be by did do does for from had has have how in is it its many much of on or that the their this to was were what when where which who why will with company companys report tell me about any show give".split())
SAME = {"loan": "borrowings", "loans": "borrowings", "debt": "borrowings", "sales": "revenue", "turnover": "revenue", "stock": "inventories", "debtors": "receivables", "creditors": "payables",
        "profit": "profit", "salary": "remuneration", "pay": "remuneration", "lawsuit": "litigation", "case": "litigation", "cases": "litigation", "auditor": "auditors", "promoter": "promoters", "msme": "micro"}
_cache = {}


def words(text):
    out = []
    for w in re.findall(r"[a-z0-9]{2,}", text.lower()):
        if w not in STOP:
            out.append(w[:-1] if len(w) > 4 and w.endswith("s") and not w.endswith("ss") else w)
    return out


def index(path):
    """Split the PDF into passages of about 900 characters: [(page, text, word counts)]"""
    import pymupdf
    from extract import page_text
    key = (str(path), path.stat().st_mtime)
    if key in _cache:
        return _cache[key]
    rows = []
    with pymupdf.open(path) as doc:
        for i, page in enumerate(doc):
            t = re.sub(r"\s+", " ", page_text(page, "text")).strip()
            for a in range(0, max(len(t) - 150, 1), 750):
                part = t[a:a + 900]
                if len(part) > 60:
                    rows.append((i + 1, part, Counter(words(part))))
    _cache.clear()                                   # keep one report in memory
    _cache[key] = rows
    return rows


def find(path, question, n=5):
    rows = index(path)
    q = words(question)
    q += [x for w in re.findall(r"[a-z]+", question.lower()) if w in SAME for x in words(SAME[w])]
    q = list(dict.fromkeys(q))
    if not q or not rows:
        return []
    N, avg = len(rows), sum(sum(c.values()) for *_x, c in rows) / len(rows)
    df = {w: sum(1 for *_x, c in rows if w in c) for w in q}
    phrase = " ".join(re.findall(r"[a-z0-9]+", question.lower()))
    scored = []
    for page, text, c in rows:
        size, s = sum(c.values()), 0
        for w in q:
            f = c.get(w, 0)
            if f:
                s += math.log(1 + (N - df[w] + 0.5) / (df[w] + 0.5)) * f * 2.5 / (f + 1.5 * (0.25 + 0.75 * size / avg))
        pairs = sum(1 for a, b in zip(q, q[1:]) if re.search(rf"{a}\w*\W+{b}", text.lower()))
        s *= 1 + 0.35 * pairs
        if s:
            scored.append((s, page, text))
    scored.sort(key=lambda x: -x[0])
    out, seen = [], set()
    for _s, page, text in scored:
        if page not in seen:
            seen.add(page); out.append((page, text))
        if len(out) == n:
            break
    return out

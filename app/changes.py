"""
changes.py - what this year's report says that last year's did not. Needs both reports.

Every sentence on the pages of the accounts, the auditor and the directors is compared with all of last year's sentences by
the words they share (Jaccard similarity). Numbers are ignored, so an updated figure is not reported as a change.
"""
import re
from collections import Counter

PAGES = re.compile(r"independent\s+auditor|notes\s+(?:to|forming)|caro|companies\s+\(auditor|director'?s'?\s+report|board'?s\s+report|management\s+discussion|secretarial\s+audit|financial\s+statements", re.I)
TOPICS = [("Audit", r"emphasis\s+of\s+matter|qualified\s+opinion|material\s+(?:weakness|uncertainty)|key\s+audit\s+matter|going\s+concern|restat(?:ed|ement)"), ("One-off items", r"exceptional\s+items?|one[- ]time|labour\s+codes?"),
          ("Accounting", r"change\s+in\s+(?:the\s+)?(?:accounting|estimate)|impair(?:ed|ment)|useful\s+li(?:fe|ves)\s+(?:was|were|has|have)|write[- ]?off|written\s+off|reclassif"),
          ("Legal and tax", r"litigation|penalt(?:y|ies)|show[- ]cause|demand\s+(?:notice|order)|disputed?\b|arbitration|search\s+and\s+seizure|settlement\s+agreement|class\s+action"), ("Loans", r"\bdefault(?:ed|s)?\b|covenant|moratorium|corporate\s+guarantee|one[- ]time\s+settlement"),
          ("Deals", r"acquir(?:ed|ition)|divest|slump\s+sale|amalgamation|demerger|buyback|preferential\s+(?:issue|allotment)"), ("Related parties", r"related\s+part(?:y|ies)"), ("Cyber and fraud", r"cyber\s*(?:security)?\s+(?:incident|attack|breach)|data\s+breach|\bfraud\b|misappropriat"), ("People", r"resign(?:ed|ation)")]
TOPICS = [(n, re.compile(p, re.I)) for n, p in TOPICS]
ROUTINE = re.compile(r"conclude\s+on\s+the|whether\s+a\s+material|material\s+uncertainty\s+exists\s+related|risk\s+refers\s+to|refers\s+to\s+the\s+risk|other\s+matters\s+to\s+be\s+included|there\s+(?:was|were|has\s+been|have\s+been)\s+no\b|by\s+default|differently[- ]abled|has\s+not\s+(?:been\s+)?default|\bnil\b|WTO", re.I)
FOOTER = re.compile(r"^(?:\S+\s+){0,3}(?:integrated\s+)?annual\s+report\s+20\d\d[-\u2013]\d\d(?:\d\d)?\s+\d{1,3}\s+", re.I)
WORD = re.compile(r"[a-z]{3,}")


def sentences(pages, all_pages=False):
    out = []
    for no, text in pages:
        if not all_pages and not PAGES.search(text):
            continue
        for s in re.split(r"(?<=[.;])\s+(?=[A-Z(])", re.sub(r"\s+", " ", text)):
            s = re.sub(r"^\((?:\d|[a-z]|[ivx]+)\)\s+", "", FOOTER.sub("", s.strip()))
            s = re.sub(r"(?<![\w`])`\s?(?=\d)", "\u20b9", s).replace("(in ` ", "(in \u20b9 ")
            w = WORD.findall(s.lower())
            if 9 <= len(w) <= 70 and len(s) < 560 and sum(c.isdigit() for c in s) / len(s) < .12:
                out.append((no, s.strip(), frozenset(w)))
    return out


def alike(a, b):
    return len(a & b) / len(a | b)


def compare(new_pages, old_pages, limit=14):
    new, old = sentences(new_pages), sentences(old_pages, True)
    if len(new) < 50 or len(old) < 50:
        return []
    where = {}
    for i, (_, _, w) in enumerate(old):
        for x in w:
            where.setdefault(x, []).append(i)
    often = {x for x, ids in where.items() if len(ids) > .03 * len(old)}
    found = []
    for no, s, w in new:
        topic = next((k for k, (_, rx) in enumerate(TOPICS) if rx.search(s)), None)
        if topic is None or ROUTINE.search(s):
            continue
        near = Counter(i for x in w if x not in often for i in where.get(x, ()))
        best = max((alike(w, old[i][2]) for i, _ in near.most_common(12)), default=0)
        if best >= .34:
            continue
        twin = next((f for f in found if alike(w, f["w"]) > .5), None)            # the same note, in standalone and consolidated accounts
        if twin:
            twin["pages"].append(no) if no not in twin["pages"] else None
        else:
            found.append({"topic": TOPICS[topic][0], "rank": (topic, best), "text": s, "pages": [no], "w": w})
    found.sort(key=lambda f: f["rank"])
    out, per = [], Counter()
    for f in found:
        per[f["topic"]] += 1
        if per[f["topic"]] <= 3:                                # a few of each topic, rather than one topic only
            out.append({"topic": f["topic"], "text": f["text"][:420], "pages": f["pages"][:6]})
    return out[:limit]

"""
extract.py - find the financial statement pages in a big PDF and turn them into rows.

Lightweight by design: uses only PyMuPDF (no AI) and reads pages one at a time,
so a 500-page report needs very little RAM.
"""
import re
import pymupdf

# ----------------------------------------------------------------- page finder
TITLES = {
    "IS": [r"statements?\s+of\s+(consolidated\s+)?(income|operations|earnings|comprehensive income)",
           r"statement\s+of\s+profit\s+(and|&)\s+loss", r"income\s+statements?",
           r"profit\s+(and|&)\s+loss\s+(account|statement)"],
    "BS": [r"balance\s+sheets?", r"statements?\s+of\s+financial\s+position"],
    "CF": [r"statements?\s+of\s+cash\s*flows?", r"cash\s*flows?\s+statements?"],
}
KEYS = {
    "IS": [r"revenue|sales|turnover", r"net income|profit for the (year|period)|net profit|net earnings",
           r"income tax|tax expense", r"operating income|income from operations|profit before tax|income before"],
    "BS": [r"total assets", r"total liabilities", r"equity", r"current assets", r"receivable"],
    "CF": [r"operating activities", r"investing activities", r"financing activities",
           r"depreciation"],
}
# lines that a real statement page prints at the start of a row (a note or policy page does not)
ANCHORS = {
    "IS": [r"(total\s+)?revenues?(\s+from\s+operations)?\b|net\s+sales", r"total\s+(income|expenses|operating\s+expenses)", r"(profit|income|loss|earnings).{0,14}\s+before\s+.{0,40}tax",
           r"(net\s+(income|profit)|profit|loss).{0,16}(for\s+the\s+(year|period)|after\s+tax)?$", r"(basic|diluted)\b|earnings?\s+per", r"finance\s+costs?|interest\s+expense", r"(total\s+)?(income\s+)?tax\s+expenses?|current\s+tax"],
    "BS": [r"total\s+assets|total$", r"total\s+(equity\s+and\s+liabilities|liabilities\s+and\s+.{0,20}equity)", r"total\s+current\s+assets|current\s+assets", r"trade\s+receivables|accounts\s+receivable",
           r"trade\s+payables|accounts\s+payable", r"(equity\s+)?share\s+capital|common\s+stock|total\s+equity", r"cash\s+and\s+(cash|bank)", r"property,?\s+plant|property\s+and\s+equipment"],
    "CF": [r"net\s+cash.{0,60}operating", r"net\s+cash.{0,60}investing", r"net\s+cash.{0,60}financing", r"net\s+(increase|decrease|change)|(change|increase).{0,14}in\s+cash",
           r"(purchase|acquisition|expenditure|payment).{0,30}(property|ppe|fixed)", r"depreciation"],
}
LEAD = r"^(?:\(?[ivxa-z\d]{1,4}[\).]\s*|[ivx]{1,5}\s+|[-\u2013\u2022]\s*)*"


def anchor_score(text, stmt):
    lines = [l.strip().lower() for l in text.splitlines() if l.strip()]
    hit = sum(1 for p in ANCHORS[stmt] if any(re.match(LEAD + "(?:" + p + ")", l) for l in lines if len(l) < 110))
    prose = sum(1 for l in lines if len(l) > 45 and not re.search(r"\d,\d{3}|\d\.\d", l)) / max(len(lines), 1)
    return 3.0 * hit - (8 if prose > 0.35 else 0)


NUM_RE = re.compile(r"^\(?-?[$₹€£¥]?\(?\d[\d,]*(\.\d+)?\)?%?$")
YEAR_RE = re.compile(r"(?<!\d)(19[5-9]\d|20[0-6]\d)(?!\d)")
UNIT_RE = re.compile(r"(?:\bin|₹|`|\brs\.?|\binr|\brupees)[\s.'\u2018\u2019(]*(?:in\s+)?(?:inr|rs\.?|₹|`|us\$|usd|indian\s+rupees)?"
                     r"[\s.'\u2018\u2019]*(millions?|thousands?|billions?|crores?|cr\b|lakhs?|lacs?)", re.I)
FY_RANGE = re.compile(r"(?<!\d)(20\d\d)\s?[-\u2013/]\s?(?:20)?(\d\d)(?!\d)")            # 2024-25 -> 2025
SHORT_DATE = re.compile(r"\b(\d{1,2}[-\s.][A-Za-z]{3,9}[-\s.,']+)(\d\d)(?!\d)")            # 31-Mar-25 -> 2025
DOT_DATE = re.compile(r"\b\d{1,2}[./-]\d{1,2}[./-](20\d\d)\b")                             # 31.03.2025
NOTE_TAIL = re.compile(r"(\s+(note\s*)?\d{1,2}(\.\d{1,2})?[A-Za-z]?(\s?\([a-z0-9]{1,3}\))*\s*[,&]?)+$", re.I)

# ----------------------------------------------------------------- text repair
# Real reports use "fi/fl" ligatures, and some embed fonts whose letters are stored 31 places early
# ("ENQMPZFF CFOFćUT FYQFOTF" is really "Employee benefits expense"). Both are repaired here.
LIGA = {"\ufb00": "ff", "\ufb01": "fi", "\ufb02": "fl", "\ufb03": "ffi", "\ufb04": "ffl", "\u00a0": " ", "\u00ad": ""}
SHIFT_SPECIAL = {"ć": "fi", "Ć": "fi", "ă": "ff", "Ă": "ff", "Ą": "ffi", "ą": "ffi", "Č": "fl", "č": "fl"}
VOCAB = set("""employee employees benefit benefits expense expenses other others financial finance asset assets liability
liabilities revenue from operations operating income profit loss for the year before after tax trade receivables payables
borrowings total current non cash and equivalents bank balances inventories property plant equipment equity share capital
cost costs of materials consumed purchases purchase stock changes in depreciation amortisation amortization items will not
be reclassified net used generated activities investing financing earnings per basic diluted statement statements notes
form integral part accompanying standalone consolidated balance sheet auditor auditors report opinion qualified basis
effect effects defined obligation remeasurement credit deferred adjustment relating investments loans provisions lease
to related party parties company goods services sales interest dividend dividends paid deposits advances reserves surplus
fraud default repayment material uncertainty going concern emphasis matter contingent""".split())


def _dec(t):
    return "".join(SHIFT_SPECIAL.get(ch, chr(ord(ch) + 31) if 32 < ord(ch) < 96 else ch) for ch in t)


def _unshift(word):
    core = word.strip(".,:;()")
    if len(core) < 2 or not any(ch in SHIFT_SPECIAL or "A" <= ch <= "[" for ch in core) or core.lower() in VOCAB:
        return word
    if re.search(r"[a-z0-9]", core):
        return word
    for cand in (_dec(core), core[0] + _dec(core[1:])):
        if cand.lower() in VOCAB:
            return word.replace(core, cand)
    return word


def clean_text(t):
    for a, b in LIGA.items():
        if a in t:
            t = t.replace(a, b)
    t = "".join(ch if ch in "\n\t" or ord(ch) >= 32 else " " for ch in t)       # control characters break Excel
    lines = []
    for ln in t.split("\n"):
        words = ln.split(" ")
        fixed = [_unshift(w) for w in words]
        hits = sum(a != b for a, b in zip(words, fixed))
        if hits >= 2 and hits >= 0.15 * len(words):          # the whole line is in the shifted font
            fixed = [f if f != w or re.search(r"[a-z0-9]", w) or len(w) < 2 or w.strip(".,:;()").lower() in VOCAB else _dec(w)
                     for w, f in zip(words, fixed)]
        lines.append(" ".join(fixed))
    return "\n".join(lines)


def years_in(raw):
    raw = FY_RANGE.sub(lambda m: str(int(m.group(1)) + 1) if int(m.group(2)) == (int(m.group(1)) + 1) % 100 else m.group(0), raw)
    raw = DOT_DATE.sub(lambda m: " " + m.group(1), raw)
    raw = SHORT_DATE.sub(lambda m: m.group(1) + "20" + m.group(2), raw)
    return YEAR_RE.findall(raw)


def score_page(text, stmt, prefer="consolidated"):
    low = text.lower()
    head = "\n".join(low.splitlines()[:25])
    s = 0.0
    for p in TITLES[stmt]:
        if re.search(p, head):
            s += 6
            break
        elif re.search(p, low):
            s += 1.5
            break
    s += sum(2 for k in KEYS[stmt] if re.search(k, low))
    nums = len(re.findall(r"\(?\d{1,3}(?:,\d{3})+\)?|\b\d{3,}\b", text))
    s += min(nums, 120) / 20.0
    if prefer and prefer in head:
        s += 2
    if prefer == "consolidated" and "standalone" in head:
        s -= 3
    # table-of-contents / index pages mention every statement but hold few numbers
    titles_hit = sum(1 for st in TITLES for p in TITLES[st] if re.search(p, low))
    if titles_hit >= 3 and nums < 40:
        s -= 8
    if re.search(r"table of contents|^index\b|contents\s*\n", head):
        s -= 5
    if "notes to" in head and stmt != "CF":
        s -= 2
    if re.search(r"condensed|quarter|three months|six months|nine months", head):
        s -= 3
    return s


# ----------------------------------------------------------------- OCR (scanned PDFs)
OCR = {"mode": "off", "tessdata": None, "cache": {}}


def configure_ocr(mode="auto", tessdata=""):
    """mode: off | auto (OCR only pages without a text layer). Needs Tesseract installed."""
    import os
    OCR["cache"] = {}
    OCR["mode"] = mode
    cands = [tessdata, os.environ.get("TESSDATA_PREFIX", ""), r"C:\Program Files\Tesseract-OCR\tessdata",
             r"C:\Program Files (x86)\Tesseract-OCR\tessdata", "/usr/share/tesseract-ocr/5/tessdata",
             "/usr/share/tesseract-ocr/4.00/tessdata"]
    OCR["tessdata"] = next((c for c in cands if c and os.path.isdir(c)), None)
    if mode != "off" and not OCR["tessdata"]:
        OCR["mode"] = "off"
        return False
    return True


def page_text(page, kind="text"):
    """Cleaned text or words of a page (ligatures and shifted fonts repaired)."""
    out = _raw_page_text(page, kind)
    if kind == "text":
        return clean_text(out)
    return [tuple(w[:4]) + (clean_text(w[4]),) + tuple(w[5:]) for w in out]


def _raw_page_text(page, kind="text"):
    """Text or words of a page; falls back to OCR for image-only pages when enabled."""
    out = page.get_text(kind)
    if OCR["mode"] == "off":
        return out
    plain = out if kind == "text" else page.get_text("text")
    if len(plain.strip()) >= 30:
        return out
    key = (page.parent.name, page.number)
    if key not in OCR["cache"]:
        try:
            tp = page.get_textpage_ocr(dpi=200, full=True, tessdata=OCR["tessdata"])
            OCR["cache"][key] = (page.get_text("text", textpage=tp), page.get_text("words", textpage=tp))
        except Exception:
            OCR["cache"][key] = ("", [])
    t, w = OCR["cache"][key]
    return t if kind == "text" else w


def parse_range(spec, n):
    if not spec:
        return range(n)
    pages = set()
    for part in spec.replace(" ", "").split(","):
        if "-" in part:
            a, b = part.split("-")
            pages.update(range(int(a) - 1, min(int(b), n)))
        elif part:
            pages.add(int(part) - 1)
    return sorted(p for p in pages if 0 <= p < n)


def scan_pdf(path, log, page_range="", on_page=None):
    """Return {stmt: [(score, page_no), ...]} best first, plus page count."""
    doc = pymupdf.open(path)
    n = doc.page_count
    rng = parse_range(page_range, n)
    scores = {k: [] for k in TITLES}
    empty_pages = 0
    ocr_on = OCR["mode"] != "off"
    for k, i in enumerate(rng):
        if ocr_on and k and k % 25 == 0 and len(OCR["cache"]) > 0:
            log(f"  ... scanned {k}/{len(rng)} pages ({len(OCR['cache'])} needed OCR)")
        t = page_text(doc[i], "text")
        if len(t.strip()) < 30:
            empty_pages += 1
            continue
        if on_page:
            on_page(i + 1, t)
        for st in TITLES:
            sc = score_page(t, st) + anchor_score(t, st)
            if sc > 14:
                scores[st].append((round(sc, 2), i))
    for st in scores:
        scores[st].sort(reverse=True)
    doc.close()
    log(f"Scanned {len(rng)} of {n} pages ({empty_pages} with no readable text).")
    return scores, n, empty_pages


# ----------------------------------------------------------------- row parser
def parse_number(tok):
    t = tok.replace("$", "").replace("₹", "").replace("€", "").replace("£", "").replace("¥", "")
    neg = t.startswith("(") or t.endswith(")") or t.startswith("-")
    t = t.strip("()-%")
    t = t.replace(",", "")
    try:
        v = float(t)
    except ValueError:
        return None
    return -v if neg else v


DASHES = {"—", "–", "-", "--", "—-", "nil", "Nil", "NIL"}
CURRENCY = {"$", "₹", "€", "£", "¥", "Rs.", "Rs", "INR", "USD"}


def page_segments(page):
    """Words of the page; a two-page spread saved as one wide page is split into its left and right halves."""
    words = page_text(page, "words")
    if page.rect.width > 1.2 * page.rect.height and words:
        mid = (page.rect.x0 + page.rect.x1) / 2
        left, right = [w for w in words if (w[0] + w[2]) / 2 < mid], [w for w in words if (w[0] + w[2]) / 2 >= mid]
        crossing = sum(1 for w in words if w[0] < mid - 3 and w[2] > mid + 3)
        if crossing <= 2 and min(len(left), len(right)) > 0.25 * len(words):
            return [left, right]
    return [words]


def statement_segments(page, stmt):
    """Only the halves that belong to this statement (a spread often holds the balance sheet next to the profit and loss)."""
    segs = page_segments(page)
    if len(segs) == 1 or not stmt:
        return segs

    def titles(ws):
        ws = sorted(ws, key=lambda w: (round(w[1] / 4), w[0]))
        head = " ".join(w[4] for w in ws[:60]).lower()
        return {st for st in TITLES if any(re.search(p, head) for p in TITLES[st])}
    found = [titles(s) for s in segs]
    keep = [s for s, t in zip(segs, found) if stmt in t or not t]
    return keep if any(stmt in t for t in found) else segs


def page_rows(page, words=None):
    """Group words into visual rows -> list of (label, [values], raw_text, [right edges])."""
    words = list(page_text(page, "words") if words is None else words)
    words.sort(key=lambda w: ((w[1] + w[3]) / 2, w[0]))
    rows, cur, cur_y = [], [], None
    for w in words:
        yc = (w[1] + w[3]) / 2
        if cur_y is None or abs(yc - cur_y) <= 3.0:
            cur.append(w)
            cur_y = yc if cur_y is None else (cur_y + yc) / 2
        else:
            rows.append(sorted(cur, key=lambda z: z[0]))
            cur, cur_y = [w], yc
    if cur:
        rows.append(sorted(cur, key=lambda z: z[0]))

    out = []
    for r in rows:
        toks = [w[4] for w in r]
        # merge "(" "1,234" ")" style splits; xs = right edge of each token
        merged, xs = [], []
        for w in r:
            t = w[4]
            if merged and t == ")" and NUM_RE.match(merged[-1] + ")"):
                merged[-1] += ")"
            elif merged and merged[-1] in ("(", "$(", "₹("):
                merged[-1] = "(" + t
                xs[-1] = w[2]
            else:
                merged.append(t)
                xs.append(w[2])
        # leading note/section numbers ("2.1 Revenue", "(a) Trade receivables") are not values
        first_alpha = next((i for i, t in enumerate(merged) if re.search(r"[A-Za-z]{2,}", t)), None)
        if first_alpha:
            merged, xs = merged[first_alpha:], xs[first_alpha:]
        label, vals, vx, seen_num = [], [], [], False
        last_word = max((i for i, t in enumerate(merged) if re.search(r"[A-Za-z]{2,}", t)), default=-1)
        for i, (t, x) in enumerate(zip(merged, xs)):
            if t in CURRENCY:
                continue
            if NUM_RE.match(t):
                v = parse_number(t)
                if v is not None:
                    vals.append(v); vx.append(x)
                    seen_num = True
                    continue
            if seen_num and t in DASHES:
                vals.append(0.0); vx.append(x)
                continue
            if not seen_num and t in DASHES and label and i > last_word:
                vals.append(0.0); vx.append(x)
                seen_num = True
                continue
            if seen_num:
                # text after numbers (rare) -> ignore
                continue
            label.append(t)
        out.append((NOTE_TAIL.sub("", " ".join(label)).strip(" :.$") if vals else " ".join(label).strip(" :.$"),
                    vals, " ".join(toks), vx))
    return out


def detect_years(rows):
    for label, vals, raw, _x in rows[:40]:
        ys = years_in(raw)
        if len(ys) >= 2:
            seen = []
            for y in ys:
                if y not in seen:
                    seen.append(y)
            return [int(y) for y in seen]
    return []


def detect_unit(text):
    m = UNIT_RE.search(text) or re.search(r"\(\s*\S{0,4}\s*(?:in\s+)?(crores?|lakhs?|lacs?|millions?)\s*\)", text, re.I)
    if not m:
        return "units not stated"
    u = m.group(1).lower()
    return {"lakhs": "lakhs", "lakh": "lakhs", "lacs": "lakhs", "lac": "lakhs", "crore": "crores", "cr": "crores"}.get(
        u, u if u.endswith("s") else u + "s")


MAJOR = [("equity", r"^(equity|shareholders'? ?funds?|shareholders.? funds?)$"),
         ("ncl", r"^non.?current liabilities$"), ("cl", r"^current liabilities$"),
         ("nca", r"^non.?current assets$"), ("ca", r"^current assets$")]


def major_section(label):
    lab = re.sub(r"^(\(?[ivxa-d\d]{1,4}[\).]\s*|[ivxa-d]+\s+)", "", label.lower().replace("\u2019", "'")).strip(" :.-")
    return next((k for k, rx in MAJOR if re.search(rx, lab)), None)


def value_columns(rows, ncol):
    """Median right edge of each year column, learnt from rows that are clearly complete."""
    good = [r[3][-ncol:] for r in rows if len(r[1]) >= ncol and r[0]]
    if ncol < 2 or len(good) < 4:
        return None
    return [sorted(g[i] for g in good)[len(good) // 2] for i in range(ncol)]


def extract_statement(path, pages, log, stmt=""):
    """Parse one or more consecutive pages into line items."""
    doc = pymupdf.open(path)
    items, years, unit, section = [], [], "units not stated", ""
    pending, major, prev_text = "", "", False
    for pno in pages:
        if pno >= doc.page_count:
            break
        page = doc[pno]
        if unit == "units not stated":
            unit = detect_unit(page_text(page, "text"))
        for seg in statement_segments(page, stmt):
            rows = page_rows(page, seg)
            if not years:
                years = detect_years(rows)
            ncol = len(years)
            cols = value_columns(rows, ncol)
            for label, vals, raw, vx in rows:
                if len(years_in(raw)) >= 2 and not re.search(r"\d,\d{3}", raw):
                    continue  # header row of years / dates ("Jan 25, 2026  Jan 26, 2025")
                if vals and not label and prev_text:
                    label = pending                 # the label was printed on the line above its numbers
                prev_text = not vals
                if stmt and len(items) > 5 and not vals and len(label) < 110 and any(
                        re.search(p, label.lower()) for st in TITLES if st != stmt for p in TITLES[st]) and not any(
                        re.search(p, label.lower()) for p in TITLES[stmt]) and re.match(r"(consolidated|standalone|statement|balance|cash|profit)", label.lower()):
                    break                                   # the next statement starts here
                if not vals:
                    major = major_section(label) or major
                    if label and len(label) < 90:
                        if len(label) <= 60:
                            section = label.rstrip(":")
                        pending = label
                    continue
                if not label or re.match(r"particulars\b", label, re.I):
                    continue
                if cols and vals:
                    # put each number under the nearest year column; a number under no column is a note reference
                    gap = min(abs(b - a) for a, b in zip(cols, cols[1:])) or 60
                    slot = {}
                    for v, x in zip(vals, vx):
                        i = min(range(ncol), key=lambda k: abs(cols[k] - x))
                        if abs(cols[i] - x) <= 0.45 * gap:
                            slot[i] = v
                    if not slot:
                        pending, prev_text = label, True       # only a note number here: the figures are on the next line
                        continue
                    vals = [slot.get(i, 0.0) for i in range(ncol)]
                if ncol and len(vals) > ncol:
                    vals = vals[-ncol:]          # drop note-reference columns
                if ncol and len(vals) < ncol:
                    continue
                if pending and (label[:1].islower() or re.match(r"\(refer", label, re.I)):
                    label = pending + " " + label
                pending = ""
                items.append({"label": label, "values": dict(zip(years, vals)) if ncol else {},
                              "section": section, "major": major, "page": pno + 1})
    doc.close()
    return {"years": years, "unit": unit, "items": items, "pages": [p + 1 for p in pages]}

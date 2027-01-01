"""
library.py - keeps the input and output folders in order, and remembers every run.

  input/Infosys/INFY_FY2026.pdf
  output/Infosys/2027-01-01 10.31 FY2026 Fast/INFY_FY2026_Fast.xlsx   the working papers
                                           INFY_FY2026_Fast.html   the page with charts
                                           Run details.txt         what was run, when and how
                                           details.json            the same, for the Library page
  output/All reports.csv                   one line for each run, opens in Excel

Nothing is erased by "Delete": it moves to a _deleted folder, until the user empties it.
"""
import csv
import json
import os
import re
import secrets
import shutil
import threading
import time
from pathlib import Path

from settings import ROOT, VERSIONS

INPUT, OUTPUT = ROOT / "input", ROOT / "output"
BIN = "_deleted"
STATUS = ["New", "In review", "Reviewed", "Sent to client"]
LOCK = threading.RLock()
FIELDS = [("company", "Company"), ("fy", "Year"), ("version_name", "Version"), ("when", "Run on"), ("status", "Status"), ("note", "Note"), ("checks", "Arithmetic checks"),
          ("score", "Health score"), ("warnings", "Warning signs"), ("sales", "Sales"), ("profit", "Profit after tax"), ("unit", "Amounts in"), ("basis", "Accounts used"),
          ("pdf_names", "PDFs read"), ("pages", "Pages read"), ("seconds", "Time taken (seconds)"), ("ai_line", "AI"), ("started_from", "Started from"), ("folder", "Folder")]


# ------------------------------------------------------------------ names and places
def safe(text, n=50):
    """A folder name that Windows accepts."""
    t = re.sub(r"[^\w .&()-]+", " ", re.sub(r"\b(limited|ltd|inc|corporation)\b\.?", "", str(text), flags=re.I))
    t = re.sub(r"\s+", " ", t).strip(" ._")[:n].strip(" .")
    return (t + " report" if re.fullmatch(r"(?i)con|prn|aux|nul|com\d|lpt\d", t) else t) or "Unknown company"


def inside(base, rel, suffix=None):
    """The file or folder at base/rel, or None when it is missing or outside base."""
    try:
        b = Path(base).resolve()
        p = (b / str(rel)).resolve()
        return p if p != b and p.is_relative_to(b) and p.exists() and (suffix is None or (p.is_file() and p.suffix.lower() == suffix)) else None
    except (OSError, ValueError):
        return None


def rel(p, base):
    return Path(p).resolve().relative_to(Path(base).resolve()).as_posix()


def find_pdf(name):
    """A PDF by its place inside input, or by its bare file name (older reports only know the name)."""
    p = inside(INPUT, name, ".pdf")
    if p and BIN not in p.parts:
        return p
    base = Path(str(name).replace("\\", "/")).name
    return next((f for f in sorted(INPUT.glob("**/*.pdf")) if f.name == base and BIN not in f.parts), None)


def free(path):
    """The same path, or the next free one: name, name (2), name (3) ..."""
    path = Path(path)
    end = path.suffix if path.suffix.lower() == ".pdf" else ""           # the dot in "10.31" is not a file type
    stem = path.name[:len(path.name) - len(end)]
    for i in range(2, 200):
        if not path.exists():
            return path
        path = path.with_name(f"{stem} ({i}){end}")
    return path


def new_run_folder(company, fy, version, when=None):
    stamp = time.strftime("%Y-%m-%d %H.%M", time.localtime(when))
    d = free(OUTPUT / safe(company) / f"{stamp} FY{fy} {VERSIONS[version]['name']}")
    d.mkdir(parents=True)
    return d


def file_pdf(path, company):
    """Move a PDF (and its download details) from the input folder into the company's own folder."""
    p = Path(path)
    if p.resolve().parent != INPUT.resolve():
        return p
    dest = INPUT / safe(company) / p.name
    try:
        dest.parent.mkdir(exist_ok=True)
        if dest.exists():
            if dest.stat().st_size != p.stat().st_size:
                dest = free(dest)
        os.replace(p, dest)
        if p.with_suffix(".json").exists():
            os.replace(p.with_suffix(".json"), dest.with_suffix(".json"))
        return dest
    except OSError:                                      # open in another program: try again next time
        return p


# ------------------------------------------------------------------ details of each run
def write_details(folder, d):
    d = {k: v for k, v in d.items() if k not in ("id", "folder", "trash")}
    tmp = folder / f"details.{secrets.token_hex(3)}.tmp"
    tmp.write_text(json.dumps(d, indent=1, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, folder / "details.json")
    f = flat(dict(d, folder=folder.name))
    lines = [f"{label + ':':<24}{f[k]}" for k, label in FIELDS if f.get(k) not in ("", None)]
    try:
        (folder / "Run details.txt").write_text("FinAgent, details of this run\n" + "=" * 60 + "\n" + "\n".join(lines) + "\n", encoding="utf-8-sig")
    except OSError:
        pass


def flat(d):
    """One simple value for each column of the list."""
    c, w = d.get("checks") or {}, d.get("warnings") or {}
    return dict(d, fy=f"FY{d.get('fy', '')}", checks=f"{c.get('pass', 0)} passed, {c.get('fail', 0)} failed" if c else "",
                warnings=f"{w.get('high', 0)} high, {w.get('medium', 0)} medium" if w else "", pdf_names=", ".join(p["name"] for p in d.get("pdfs", [])),
                score="" if d.get("score") is None else d["score"])


def read(folder, base=None):
    try:
        d = json.loads((folder / "details.json").read_text(encoding="utf-8"))
        d["id"] = d["folder"] = rel(folder, OUTPUT)
        d["trash"] = BIN in Path(d["id"]).parts
        d["page_ok"], d["excel_ok"] = (folder / d["page"]).is_file(), (folder / d["excel"]).is_file()
        return d
    except (OSError, ValueError, KeyError, TypeError):
        return None


def runs(trash=False):
    out = [d for f in OUTPUT.glob("**/details.json") if (d := read(f.parent)) and d["trash"] == trash]
    return sorted(out, key=lambda d: d.get("when", ""), reverse=True)


def pdfs(trash=False):
    used = {}
    for r in runs():
        for p in r.get("pdfs", []):
            used[p["name"]] = used.get(p["name"], 0) + 1
    out = []
    for f in INPUT.glob("**/*.pdf"):
        r = rel(f, INPUT)
        if (BIN in Path(r).parts) != trash:
            continue
        st = f.stat()
        parts = [x for x in Path(r).parts[:-1] if x != BIN]
        out.append({"id": r, "name": f.name, "company": parts[0] if parts else "", "mb": round(st.st_size / 1e6, 1), "added": time.strftime("%Y-%m-%d %H:%M", time.localtime(st.st_mtime)), "t": st.st_mtime, "used": used.get(f.name, 0)})
    return sorted(out, key=lambda p: -p["t"])


def write_list():
    """output/All reports.csv, kept up to date. If it is open in Excel, it is updated the next time."""
    with LOCK:
        tmp = OUTPUT / f"list.{secrets.token_hex(3)}.tmp"
        try:
            with open(tmp, "w", newline="", encoding="utf-8-sig") as fh:
                w = csv.writer(fh)
                w.writerow([label for _, label in FIELDS])
                for d in runs():
                    f = flat(d)
                    # a leading = + - @ would be run as a formula by Excel
                    w.writerow(["'" + v if isinstance(v := f.get(k, ""), str) and v[:1] in "=+-@\t" and v else v for k, _ in FIELDS])
            os.replace(tmp, OUTPUT / "All reports.csv")
        except OSError:
            tmp.unlink(missing_ok=True)


# ------------------------------------------------------------------ actions of the Library page
def update(run_id, status=None, note=None):
    with LOCK:
        f = inside(OUTPUT, run_id)
        d = f and read(f)
        if not d:
            return {"error": "This report is no longer there. Reload the page."}
        if status is not None:
            if status not in STATUS:
                return {"error": "Unknown status"}
            d["status"] = status
        if note is not None:
            d["note"] = re.sub(r"\s+", " ", str(note)).strip()[:500]
        d["changed"] = time.strftime("%Y-%m-%d %H:%M")
        try:
            write_details(f, d)
        except OSError:
            return {"error": "The change could not be saved. Close the files of this report and try again."}
        write_list()
        return {"ok": True}


def _base(kind):
    return OUTPUT if kind == "report" else INPUT


def _item(kind, item_id):
    """Only a real run folder or a real PDF can be moved, never a whole company folder or anything else."""
    p = inside(_base(kind), item_id, ".pdf" if kind == "pdf" else None)
    return p if p and (kind == "pdf" or (p / "details.json").is_file()) else None


def _move(p, dest):
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest = free(dest)
    os.rename(p, dest)
    side = p.with_suffix(".json")
    if p.suffix.lower() == ".pdf" and side.exists():
        os.replace(side, dest.with_suffix(".json"))
    try:
        p.parent.rmdir()                                 # only works when the folder is empty
    except OSError:
        pass


def move(kind, item_id, to_trash):
    with LOCK:
        base, p = _base(kind), _item(kind, item_id)
        if not p:
            return {"error": "It is no longer there. Reload the page."}
        r = Path(rel(p, base))
        if (r.parts[0] == BIN) == to_trash:
            return {"ok": True}
        try:
            _move(p, base / BIN / r if to_trash else base / Path(*r.parts[1:]))
        except OSError:
            return {"error": "Windows is still using it. Close the Excel file or PDF, then try again."}
        write_list()
        return {"ok": True}


def empty():
    """Erase for good what is in the _deleted folders. Only files that this library put there."""
    with LOCK:
        left = 0
        for d in runs(trash=True):
            f = inside(OUTPUT, d["id"])
            shutil.rmtree(f, ignore_errors=True)
            left += f.exists()
        for p in pdfs(trash=True):
            f = inside(INPUT, p["id"], ".pdf")
            try:
                f.with_suffix(".json").unlink(missing_ok=True)
                f.unlink()
            except OSError:
                left += 1
        for b in (INPUT / BIN, OUTPUT / BIN):
            for d in sorted((x for x in b.glob("**/") if x.is_dir()), key=lambda x: -len(x.parts)):
                try:
                    d.rmdir()
                except OSError:
                    pass
        return {"error": f"{left} item(s) are still open in another program. Close them and try again."} if left else {"ok": True}


# ------------------------------------------------------------------ once: put older files in order
def page_data(html):
    """The figures stored inside a report page."""
    t = Path(html).read_text(encoding="utf-8")
    return json.loads(re.search(r'<script type="application/json" id="data">(.*?)</script>', t, re.S).group(1))


def details_from_page(d, when):
    """Run details, worked out from a report page."""
    flags, last = d.get("flags", []), d.get("last", {})
    return {"company": d["company"], "symbol": d.get("symbol", ""), "fy": d["act"][-1], "version": d["version"], "version_name": d["version_name"], "when": time.strftime("%Y-%m-%d %H:%M", time.localtime(when)),
            "status": "New", "note": "", "checks": {"pass": sum(a["status"] == "PASS" for a in d["audit"]), "fail": sum(a["status"] == "FAIL" for a in d["audit"])}, "score": d.get("score"),
            "warnings": {"high": sum(f["severity"] == "HIGH" for f in flags), "medium": sum(f["severity"] == "MEDIUM" for f in flags)},
            "sales": last.get("revenue"), "profit": last.get("net_income"), "unit": f"{d.get('cur', '')} {d['unit']}".strip(), "basis": d.get("basis", ""), "pdfs": [{"name": f["name"]} for f in d["files"]], "pages": d.get("pages"),
            "ai_line": d["ai_line"], "ai_model": d.get("ai_model", "") if d["version"] != "fast" else ""}


def tidy():
    """Move loose files from older versions into the folders above. Files it does not know stay where they are."""
    import view
    moved = 0
    with LOCK:
        for d in (INPUT, OUTPUT):
            d.mkdir(exist_ok=True)
        old = OUTPUT / "selftest"                            # sample files of the self-test; they are made in logs now
        if old.is_dir():
            for f in old.iterdir():
                if re.fullmatch(r"(us_10k|india_indas|sme_as)_test(_model)?\.(pdf|xlsx|html)", f.name):
                    try:
                        f.unlink()
                    except OSError:
                        pass
            if not any(old.iterdir()):
                old.rmdir()
        for f in INPUT.glob("*.pdf"):
            try:
                meta = json.loads(f.with_suffix(".json").read_text(encoding="utf-8"))
                moved += file_pdf(f, meta["company"]) != f
            except (OSError, ValueError, KeyError):
                continue
        for h in OUTPUT.glob("*.html"):
            x, folder = h.with_suffix(".xlsx"), None
            try:
                d = page_data(h)
                when = h.stat().st_mtime
                if x.exists():
                    with open(x, "r+b"):                 # open in Excel: leave it for the next time
                        pass
                folder = new_run_folder(d["company"], d["act"][-1], d["version"], when)
                info = dict(details_from_page(d, when), page=h.name, excel=x.name, started_from="Made before version 4.1")
                for f in d["files"]:
                    p = find_pdf(f["name"])
                    if p:
                        p = file_pdf(p, d["company"])
                        f.update(id=rel(p, INPUT), href=Path(os.path.relpath(p, folder)).as_posix())
                (folder / h.name).write_text(view.render(d), encoding="utf-8")       # drawn again, so that it has the newest page
                if x.exists():
                    os.replace(x, folder / x.name)
                write_details(folder, info)
                h.unlink()
                moved += 1
            except (OSError, ValueError, KeyError, AttributeError, TypeError):
                if folder and not any(folder.iterdir()):
                    folder.rmdir()
        write_list()
    return moved

"""
web.py - the FinAgent app: a small web page that runs only on this PC.

  python web.py [fast|local|cloud] [report.pdf ...]

It listens on 127.0.0.1, so other computers cannot open it. Every action needs a secret that only
our own page has, so another website open in the browser cannot use it either.
"""
import json
import os
import re
import secrets
import shutil
import socket
import sys
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent))
import settings  # noqa: E402
from settings import PROVIDERS, ROOT, VERSIONS  # noqa: E402
import library  # noqa: E402

INPUT, OUTPUT, LOGS = ROOT / "input", ROOT / "output", ROOT / "logs"
TOKEN = secrets.token_urlsafe(24)
SESSION = LOGS / "session.json"
PORTS = range(8765, 8785)
MAX_PDF = 400 * 1024 * 1024
JOB = {"state": "idle"}
LOCK = threading.Lock()
START = {"version": "fast", "files": []}


def unique(folder, name, size):
    """A safe place for a PDF in the input folder; the same file is not stored twice."""
    stem = re.sub(r"[^\w .&()-]+", "_", Path(name).stem).strip(" .")[:90] or "report"
    for i in range(1, 100):
        p = folder / f"{stem}{'' if i == 1 else f' ({i})'}.pdf"
        if not p.exists() or p.stat().st_size == size:
            return p
    return folder / f"{stem} {int(time.time())}.pdf"


def bring_in(path):
    """Copy a dropped PDF into the input folder, so that page links in the report work."""
    path = Path(path).resolve()
    if path.is_relative_to(INPUT.resolve()):
        return path
    dest = unique(INPUT, path.name, path.stat().st_size)
    if not dest.exists():
        shutil.copy2(path, dest)
    return dest


def reports(limit=None):
    keep = ("id", "company", "fy", "version", "version_name", "when", "status", "note", "checks", "score", "warnings", "sales", "profit", "unit", "basis", "pdfs", "pages", "seconds", "ai_line", "started_from", "page", "excel", "page_ok", "excel_ok", "trash")
    return [{k: r.get(k) for k in keep} for r in library.runs()[:limit]]


def state():
    import local_ai
    cp = settings.parser()
    lo, cl = settings.ai_settings(cp, "local"), settings.ai_settings(cp, "cloud")
    return {"versions": VERSIONS, "start": START, "providers": {k: {"name": v["name"], "key_page": v["key_page"]} for k, v in PROVIDERS.items()},
            "ready": {"fast": True, "local": local_ai.ready(lo["model"]), "cloud": bool(cl["api_key"])},
            "local_model": lo["model"], "cloud": {"provider": next((k for k, v in PROVIDERS.items() if v["name"] == cl["provider"]), "groq"), "model": cl["model"]},
            "pdfs": library.pdfs()[:60], "reports": reports(5), "total": len(library.runs()), "job": JOB}


def whole_library():
    """Everything the Library page shows."""
    size = sum(f.stat().st_size for d in (INPUT, OUTPUT) for f in d.glob("**/*") if f.is_file())
    return {"versions": VERSIONS, "status": library.STATUS, "runs": reports(), "pdfs": library.pdfs(), "mb": round(size / 1e6, 1),
            "deleted": [{"kind": "report", "id": r["id"], "name": f"{r['company']} FY{r['fy']}, {r['version_name']}, {r['when']}"} for r in library.runs(trash=True)]
            + [{"kind": "pdf", "id": p["id"], "name": p["name"]} for p in library.pdfs(trash=True)]}


def begin(kind, work):
    """Run one long task at a time in the background. work(progress) returns the result."""
    with LOCK:
        if JOB.get("state") == "working":
            return {"error": "FinAgent is still busy with the last task. Wait for it to finish, or press Stop."}
        JOB.clear()
        JOB.update(id=secrets.token_hex(4), kind=kind, state="working", pct=0, text="Starting ...", stop=False)

    def progress(text, frac=None):
        import finagent
        if JOB.get("stop"):
            raise finagent.Cancelled()
        JOB["text"] = text
        JOB["pct"] = None if frac is None else round(frac * 100, 1)

    def go():
        import finagent
        try:
            JOB["result"] = work(progress)
            JOB.update(state="done", pct=100)
        except finagent.Cancelled:
            JOB.update(state="stopped", text="Stopped.")
        except SystemExit:
            why = next((re.sub(r"^\[.*?\] (ERROR: )?", "", x) for x in reversed(finagent.LOG) if "ERROR" in x), "The report could not be read.")
            JOB.update(state="failed", text=why)
        except Exception as e:
            import traceback
            LOGS.mkdir(exist_ok=True)
            (LOGS / "last_error.txt").write_text(traceback.format_exc(), encoding="utf-8")
            JOB.update(state="failed", text=str(e) if type(e).__name__ in ("FetchError", "Problem") else f"Something went wrong ({type(e).__name__}). Run FIX_PROBLEMS.bat. Details: logs\\last_error.txt")
    threading.Thread(target=go, daemon=True).start()
    return {"ok": True}


class Problem(Exception):
    pass


def do_run(names, version):
    def work(progress):
        import finagent
        cfg = dict(settings.load(version=version), started_from="Web page")
        finagent.PROGRESS = lambda pct, text: progress(text, pct / 100)
        try:
            out, _res, _snap = finagent.run([str(INPUT / n) for n in names], cfg)
        finally:
            finagent.PROGRESS = None
            LOGS.mkdir(exist_ok=True)
            (LOGS / "last_run.log").write_text("\n".join(finagent.LOG), encoding="utf-8")
        return {"report": library.rel(Path(out).with_suffix(".html"), OUTPUT)}
    settings.save("general", "version", version)             # START.bat opens with the version used last
    return begin("run", work)


def do_local(model):
    def work(progress):
        import local_ai
        settings.save("local_ai", "model", model)
        why = local_ai.ensure(model, progress)
        if why:
            raise Problem(why)
        return {"message": "Local AI is ready."}
    return begin("local", work)


def do_cloud(provider, key):
    def work(progress):
        import ai
        progress("Testing the key ...")
        cp = settings.parser()
        old = settings.ai_settings(cp, "cloud")
        cfg = {"enabled": True, "api_base": PROVIDERS[provider]["base"], "model": PROVIDERS[provider]["model"], "api_key": key or old["api_key"], "timeout": "60"}
        why, model = ai.connect(cfg)
        if why and "limit" not in why:
            raise Problem(f"The AI did not accept it: {why}. Copy the whole key again from the {PROVIDERS[provider]['name']} page.")
        settings.save("cloud_ai", "provider", provider)
        settings.save("cloud_ai", "model", model)
        settings.save("cloud_ai", "api_key", cfg["api_key"])
        return {"message": f"Cloud AI is ready: {model} on {PROVIDERS[provider]['name']}."}
    return begin("cloud", work)


def do_fetch(symbol, years):
    def work(progress):
        import fetch
        progress(f"Looking for {symbol} on the NSE website ...")
        files = fetch.get_india(symbol, years)
        return {"files": [library.rel(f, INPUT) for f in files], "message": f"Downloaded {len(files)} report(s)."}
    return begin("fetch", work)


def do_ask(name, question, version):
    import ai
    import ask
    html = library.inside(OUTPUT, name, ".html")
    if not html:
        return {"error": "This report file is missing."}
    data = library.page_data(html)
    hits, found = [], False
    for f in data["files"]:
        p = library.find_pdf(f.get("id") or f["name"]) or library.find_pdf(f["name"])
        found = found or bool(p)
        if p and (f["name"] == data["newest"] or len(data["files"]) == 1):
            hits += [{"file": p.name, "page": pg, "text": tx} for pg, tx in ask.find(p, question)]
    if not found:
        return {"error": "The PDF is no longer in the input folder, so it cannot be searched."}
    out = {"passages": hits, "answer": ""}
    if version in ("local", "cloud") and hits:
        cfg = settings.ai_settings(settings.parser(), version)
        if version == "local":
            import local_ai
            local_ai.start()
        msgs = []
        out["answer"] = ai.answer(cfg, question, [(h["page"], h["text"]) for h in hits[:4 if version == "local" else 5]], msgs.append) or \
            "The AI could not answer now" + (f" ({ai.STATS[-1][2]})" if ai.STATS and ai.STATS[-1][2] else "") + ". The best matching passages are below."
    return out


class H(BaseHTTPRequestHandler):
    server_version = "FinAgent"
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def reply(self, body, ctype="application/json", code=200, extra=None):
        if not isinstance(body, bytes):
            body = (body if isinstance(body, str) else json.dumps(body, ensure_ascii=False)).encode("utf-8")
        self.send_response(code)
        for k, v in {"Content-Type": ctype + ("; charset=utf-8" if "pdf" not in ctype and "sheet" not in ctype else ""), "Content-Length": str(len(body)), "Cache-Control": "no-store",
                     "X-Content-Type-Options": "nosniff", "X-Frame-Options": "DENY", "Referrer-Policy": "no-referrer", **(extra or {})}.items():
            self.send_header(k, v)
        if self.close_connection:
            self.send_header("Connection", "close")      # without this, the next request may go out on a connection that is about to close
        self.end_headers()
        try:
            self.wfile.write(body)
        except OSError:
            pass

    def ours(self):
        """Only accept requests addressed to this PC by name: stops other sites from reaching in."""
        return self.headers.get("Host", "") in (f"127.0.0.1:{self.server.server_port}", f"localhost:{self.server.server_port}")

    def page(self, text):
        csp = "default-src 'self'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
        self.reply(text, "text/html", extra={"Content-Security-Policy": csp})

    def do_GET(self):
        if not self.ours():
            return self.reply("Not allowed", "text/plain", 403)
        u = urlparse(self.path)
        tok = f"<script>window.FA_TOKEN={json.dumps(TOKEN)}</script>"
        if u.path in ("/", "/library"):
            w = Path(__file__).parent / "web"
            n = "home" if u.path == "/" else "library"
            t = (w / f"{n}.html").read_text(encoding="utf-8").replace("/*CSS*/", "\n".join((w / c).read_text(encoding="utf-8") for c in ("style.css", "app.css")))
            t = t.replace("/*JS*/", "\n".join((w / j).read_text(encoding="utf-8") for j in ("common.js", f"{n}.js")))
            return self.page(t.replace("<!--TOKEN-->", tok))
        if u.path == "/api/hello":
            return self.reply({"app": "finagent", "root": str(ROOT)})
        if u.path.startswith("/report/") and (f := library.inside(OUTPUT, unquote(u.path[8:]), ".html")):
            return self.page(f.read_text(encoding="utf-8").replace('<script type="application/json"', tok + '<script type="application/json"', 1))
        if u.path.startswith("/pdf/") and (f := library.find_pdf(unquote(u.path[5:]))):
            return self.reply(f.read_bytes(), "application/pdf", extra={"Content-Disposition": "inline; filename*=UTF-8''" + quote(f.name)})
        if u.path.startswith("/guide") and (ROOT / "GUIDE.pdf").is_file():
            return self.reply((ROOT / "GUIDE.pdf").read_bytes(), "application/pdf")
        return self.reply("Not found", "text/plain", 404)

    def skip(self, size):
        """Before a refusal: read what was sent (at most 1 MB, 2 seconds). Closing with unread data can cut the connection before the answer arrives."""
        self.close_connection = True
        try:
            self.connection.settimeout(2)
            self.rfile.read(max(0, min(size, 1 << 20)))
        except OSError:
            pass

    def do_POST(self):
        size = int(self.headers.get("Content-Length") or 0)
        if not self.ours() or not secrets.compare_digest(self.headers.get("X-FinAgent", ""), TOKEN):
            self.skip(size)
            return self.reply({"error": "Not allowed. Reload the page."}, code=403)
        u = urlparse(self.path)
        try:
            if u.path == "/api/upload":
                return self.reply(self.upload(parse_qs(u.query).get("name", ["report.pdf"])[0], size))
            if size > 200_000:
                self.skip(size)
                return self.reply({"error": "Too large"}, code=413)
            b = json.loads(self.rfile.read(size) or b"{}")
            self.reply(self.act(u.path, b))
        except (ValueError, KeyError, TypeError, AttributeError) as e:
            self.reply({"error": f"Could not do that ({type(e).__name__})."}, code=400)

    def upload(self, name, size):
        if not 0 < size <= MAX_PDF:
            self.skip(size)
            return {"error": "The file is empty or larger than 400 MB."}
        INPUT.mkdir(exist_ok=True)
        tmp = INPUT / f"upload_{secrets.token_hex(4)}.tmp"
        left, head = size, b""
        with open(tmp, "wb") as f:
            while left:
                part = self.rfile.read(min(left, 1 << 20))
                if not part:
                    break
                head = head or part[:1024]
                f.write(part); left -= len(part)
        if left or b"%PDF" not in head:
            tmp.unlink()
            return {"error": "This is not a PDF file."}
        dest = unique(INPUT, name, size)
        os.replace(tmp, dest)
        return {"name": dest.name}

    def act(self, path, b):
        version = b.get("version", "fast")
        if path == "/api/state":
            return state()
        if path == "/api/job":
            return JOB
        if path == "/api/stop":
            JOB["stop"] = True
            return {"ok": True}
        if version not in VERSIONS:
            return {"error": "Unknown version"}
        if path == "/api/run":
            names = [str(n) for n in b["files"]][:5]
            if not names or not all(library.inside(INPUT, n, ".pdf") for n in names):
                return {"error": "Choose at least one PDF first."}
            return do_run(names, version)
        if path == "/api/local":
            model = b.get("model", "qwen2.5:1.5b")
            return do_local(model) if re.fullmatch(r"[\w.\-]+(:[\w.\-]+)?", model) else {"error": "Unknown model"}
        if path == "/api/cloud":
            key = str(b.get("key", "")).strip()
            if b.get("provider") not in PROVIDERS or not re.fullmatch(r"[\x21-\x7e]{0,300}", key):
                return {"error": "The key has unexpected characters. Copy it again."}
            return do_cloud(b["provider"], key)
        if path == "/api/fetch":
            return do_fetch(str(b["symbol"]).strip().upper(), max(1, min(int(b.get("years", 2)), 5)))
        if path == "/api/ask":
            return do_ask(b["name"], str(b["q"])[:300], version)
        if path == "/api/library":
            return whole_library()
        if path == "/api/update":
            return library.update(str(b["id"]), b.get("status"), b.get("note"))
        if path in ("/api/delete", "/api/restore"):
            if JOB.get("state") == "working":
                return {"error": "FinAgent is building a report. Wait for it to finish first."}
            return library.move("pdf" if b.get("kind") == "pdf" else "report", str(b["id"]), path == "/api/delete")
        if path == "/api/empty":
            return library.empty()
        if path == "/api/open":
            want = str(b.get("name") or "")
            f = {"": OUTPUT, "input": INPUT, "list": OUTPUT / "All reports.csv"}.get(want) or library.inside(OUTPUT, want)
            if not f or not f.exists() or (f.is_file() and f.suffix not in (".xlsx", ".csv")):
                return {"error": "The Excel file is missing from the output folder."}
            if os.name == "nt":
                os.startfile(f)
                return {"ok": True}
            return {"error": f"Open it from {f}"}
        if path == "/api/quit":
            threading.Thread(target=self.server.shutdown, daemon=True).start()
            return {"ok": True}
        return {"error": "Unknown action"}


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = os.name != "nt"            # on Windows this flag would let two copies share a port


def on_window_close():
    """Windows: when the black window is closed, stop the local AI too, so that no memory stays in use."""
    if os.name != "nt":
        import signal
        signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
        return
    import ctypes

    def handler(_event):
        import local_ai
        local_ai.stop()
        return False
    main.keep = ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.c_uint)(handler)          # must stay referenced
    ctypes.windll.kernel32.SetConsoleCtrlHandler(main.keep, 1)


def running_copy():
    """Address of a FinAgent from this same folder that is already open, if any."""
    try:
        import requests
        s = requests.Session(); s.trust_env = False
        d = json.loads(SESSION.read_text(encoding="utf-8"))
        r = s.get(d["url"] + "api/hello", timeout=2).json()
        return d if r.get("app") == "finagent" and r.get("root") == str(ROOT) else None
    except Exception:
        return None


def main(argv):
    flags = [a for a in argv if a.startswith("--")]
    args = [a for a in argv if not a.startswith("--")]
    version = args.pop(0).lower() if args and args[0].lower() in VERSIONS else settings.load()["version"]
    for d in (INPUT, OUTPUT, LOGS):
        d.mkdir(exist_ok=True)
    files = []
    for a in args:
        if a.lower().endswith(".pdf") and os.path.isfile(a):
            files.append(library.rel(bring_in(a), INPUT))
        else:
            print(f"  Skipped (not a PDF file): {a}")
    v = VERSIONS[version]
    query = f"?v={version}" + "".join("&f=" + quote(f) for f in files)
    copy = running_copy()
    if copy:
        print("  FinAgent is already open. Showing it in your browser.")
        if "--no-browser" not in flags:
            webbrowser.open(copy["url"] + query)
        return 0
    srv = None
    for port in PORTS:
        try:
            srv = Server(("127.0.0.1", port), H)
            break
        except OSError:
            continue
    if not srv:
        print("  [!] No free port was found. Restart the PC and try again.")
        return 1
    moved = library.tidy()
    if moved:
        print(f"  Put {moved} older file(s) in order: one folder for each company.")
    START.update(version=version, files=files)
    url = f"http://127.0.0.1:{srv.server_port}/"
    SESSION.write_text(json.dumps({"url": url}), encoding="utf-8")
    print("=" * 66)
    print(f"   FinAgent  |  Version {v['no']}: {v['name'].upper()}  |  {v['tag']}")
    print("=" * 66)
    print(f"   Your browser opens by itself. If it does not, open:  {url}")
    print("   Keep this window open while you work. Close it when you are done.")
    print("=" * 66, flush=True)
    if "--no-browser" not in flags:
        threading.Timer(0.6, lambda: webbrowser.open(url + query)).start()
    on_window_close()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        import local_ai
        local_ai.stop()
        SESSION.unlink(missing_ok=True)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

"""
local_ai.py - sets up and runs the AI that lives on this PC (version 2).

Uses the official open-source Ollama engine. Only its processor (CPU) files are fetched: about 34 MB
instead of the normal 1.8 GB package, because the rest is for graphics cards. Each file is checked against
a known fingerprint (engine_files.json). The engine and the model stay inside the FinAgent folder.
"""
import hashlib
import io
import json
import os
import shutil
import subprocess
import time
import zipfile
from pathlib import Path

from settings import LOCAL_PORT, ROOT

ENGINE_DIR = ROOT / "runtime" / "ollama"
MODELS = ROOT / "models"
BASE = f"http://127.0.0.1:{LOCAL_PORT}"
LOGF = ROOT / "logs" / "local_ai.log"
_proc = None


def _session():
    import requests
    s = requests.Session()
    s.trust_env = False                                  # never send local traffic through an office proxy
    return s


def note(msg):
    LOGF.parent.mkdir(exist_ok=True)
    with open(LOGF, "a", encoding="utf-8") as f:
        f.write(f"[{time.strftime('%d %b %H:%M:%S')}] {msg}\n")


def engine():
    """Path of a usable engine: ours first, then an Ollama that is already installed."""
    exe = "ollama.exe" if os.name == "nt" else "ollama"
    own = ENGINE_DIR / exe
    if own.exists() and (ENGINE_DIR / "complete").exists():
        return str(own)
    for c in (shutil.which("ollama"), os.path.expandvars(r"%LOCALAPPDATA%\Programs\Ollama\ollama.exe"),
              os.path.expandvars(r"%ProgramFiles%\Ollama\ollama.exe")):
        if c and os.path.exists(c):
            return c
    return None


def up():
    try:
        return _session().get(BASE + "/api/version", timeout=3).status_code == 200
    except Exception:
        return False


def models():
    try:
        return [m["name"] for m in _session().get(BASE + "/api/tags", timeout=5).json().get("models", [])]
    except Exception:
        return []


def has_model(model):
    """True when the model is already in the FinAgent folder (works even when the engine is not running)."""
    name, _, tag = model.partition(":")
    return (MODELS / "manifests" / "registry.ollama.ai" / "library" / name / (tag or "latest")).exists()


def ready(model):
    return bool(engine()) and has_model(model)


class _Remote(io.RawIOBase):
    """Lets zipfile read single files out of a zip on the internet without downloading all of it."""
    def __init__(self, url):
        import requests
        self.s = requests.Session()
        r = self.s.head(url, allow_redirects=True, timeout=30); r.raise_for_status()
        self.url, self.size, self.pos = r.url, int(r.headers["content-length"]), 0

    def seekable(self): return True
    def readable(self): return True
    def tell(self): return self.pos

    def seek(self, off, whence=0):
        self.pos = {0: off, 1: self.pos + off, 2: self.size + off}[whence]
        return self.pos

    def readinto(self, b):
        if self.pos >= self.size:
            return 0
        end = min(self.pos + len(b), self.size) - 1
        for attempt in range(4):
            try:
                r = self.s.get(self.url, headers={"Range": f"bytes={self.pos}-{end}"}, timeout=60)
                if r.status_code == 206 and len(r.content) == end - self.pos + 1:
                    break
                raise OSError(f"unexpected answer {r.status_code}")
            except Exception:
                if attempt == 3:
                    raise
                time.sleep(2 * attempt + 1)
        b[:len(r.content)] = r.content
        self.pos += len(r.content)
        return len(r.content)


def install_engine(progress):
    """Fetch the processor-only engine files for Windows into runtime/ollama."""
    want = json.loads((Path(__file__).parent / "engine_files.json").read_text())
    url = f"https://github.com/ollama/ollama/releases/download/{want['version']}/ollama-windows-amd64.zip"
    progress("Getting the AI engine (34 MB) ...", 0)
    tmp = ENGINE_DIR.with_name("ollama_new")
    shutil.rmtree(tmp, ignore_errors=True)
    with zipfile.ZipFile(io.BufferedReader(_Remote(url), 1 << 20)) as z:
        sizes = {i.filename: i.file_size for i in z.infolist()}
        total, done = sum(sizes.get(n, 0) for n in want["files"]) or 1, 0
        for name, sha in want["files"].items():
            data = z.read(name)
            if hashlib.sha256(data).hexdigest() != sha:
                raise OSError(f"{name} does not match its known fingerprint")
            p = tmp / name
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(data)
            done += len(data)
            progress(f"Getting the AI engine: {done / total:.0%}", done / total)
    (tmp / "complete").write_text(want["version"])
    shutil.rmtree(ENGINE_DIR, ignore_errors=True)
    for attempt in range(6):                             # an antivirus may still be scanning the new files
        try:
            tmp.rename(ENGINE_DIR)
            return
        except OSError:
            if attempt == 5:
                raise
            time.sleep(2)


def start(progress=lambda *_: None):
    """Start the engine on our own port. It stops when FinAgent's window is closed."""
    global _proc
    if up():
        return True
    exe = engine()
    if not exe:
        return False
    progress("Starting the AI engine ...", None)
    LOGF.parent.mkdir(exist_ok=True)
    MODELS.mkdir(exist_ok=True)
    env = dict(os.environ, OLLAMA_MODELS=str(MODELS), OLLAMA_HOST=f"127.0.0.1:{LOCAL_PORT}", OLLAMA_NO_CLOUD="1",
               OLLAMA_CONTEXT_LENGTH="4096", OLLAMA_NUM_PARALLEL="1", OLLAMA_KEEP_ALIVE="10m",
               NO_PROXY="127.0.0.1,localhost")
    with open(LOGF, "ab") as out:
        _proc = subprocess.Popen([exe, "serve"], env=env, stdout=out, stderr=out, stdin=subprocess.DEVNULL)
    for _ in range(60):
        time.sleep(0.5)
        if up():
            return True
        if _proc.poll() is not None:
            break
    return False


def stop():
    """Stop only the engine that FinAgent started itself."""
    global _proc
    if _proc and _proc.poll() is None:
        if os.name == "nt":                              # also ends the helper process that holds the model
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(_proc.pid)], capture_output=True)
        _proc.terminate()
        try:
            _proc.wait(10)
        except subprocess.TimeoutExpired:
            _proc.kill()
    _proc = None


def pull(model, progress):
    """Download the model with live progress. A broken download continues where it stopped."""
    last = ""
    for attempt in range(5):
        try:
            with _session().post(BASE + "/api/pull", json={"model": model}, stream=True, timeout=(10, 120)) as r:
                for line in r.iter_lines():
                    if not line:
                        continue
                    d = json.loads(line)
                    if d.get("error"):
                        raise OSError(d["error"])
                    if d.get("total"):
                        f = d.get("completed", 0) / d["total"]
                        progress(f"Downloading the AI model {model}: {d.get('completed', 0) / 1e6:,.0f} of {d['total'] / 1e6:,.0f} MB", f)
                    if d.get("status") == "success":
                        return True
        except Exception as e:
            last = str(e)[:200]
            note(f"model download attempt {attempt + 1}: {last}")
            progress("The connection dropped. Trying again ...", None)
            time.sleep(3)
    raise OSError(f"could not download the model ({last})")


def ensure(model, progress=lambda *_: None):
    """Make version 2 ready. Returns '' when it is, otherwise the problem and what to do, in plain words."""
    note(f"--- setup for {model}")
    try:
        if not engine():
            if os.name != "nt":
                return "Install Ollama from ollama.com/download first."
            try:
                install_engine(progress)
            except Exception as e:
                note(f"engine download: {type(e).__name__}: {e}")
                return ("The AI engine could not be downloaded. Office or college Wi-Fi often blocks it: try a mobile hotspot, "
                        "or install Ollama yourself from ollama.com/download, then try again.")
        if not start(progress):
            note("engine did not start")
            return "The AI engine did not start. An antivirus may have blocked it. Allow FinAgent\\runtime\\ollama, then try again."
        if not has_model(model) and model not in models():
            free = shutil.disk_usage(ROOT).free / 1e9
            if free < 4:
                return f"Only {free:.1f} GB of disk space is free. The AI model needs about 4 GB. Free some space, then try again."
            try:
                pull(model, progress)
            except OSError as e:
                return f"The AI model did not finish downloading: {e}. Try again; it continues where it stopped."
        progress("Testing the AI ...", None)
        import ai
        problem = ai.ping({"api_base": BASE + "/v1", "model": model, "timeout": "240"})
        note(f"test: {problem or 'OK'}")
        if problem:
            return f"The AI started but did not answer ({problem}). Close other apps to free memory, then try again."
        progress("Local AI is ready", 1)
        return ""
    except Exception as e:
        note(f"{type(e).__name__}: {e}")
        return f"Local AI setup stopped: {type(e).__name__}. Details are in logs\\local_ai.log."

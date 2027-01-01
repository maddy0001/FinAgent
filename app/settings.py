"""
settings.py - reads and writes config.ini, and describes the three versions of FinAgent.
"""
import configparser
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CFG = ROOT / "config.ini"
LOCAL_PORT = 11435                      # our own engine: does not clash with an Ollama you already use (11434)

APP_VERSION = "5.1.1"
VERSIONS = {
    "fast": {"no": 1, "name": "Fast", "tag": "No AI. Rules and arithmetic only.", "adds": "All figures, charts, checks and working papers",
             "where": "Everything stays on this PC", "speed": "About 10 seconds", "needs": "Nothing extra"},
    "local": {"no": 2, "name": "Local AI", "tag": "Adds a small AI that runs on this PC.", "adds": "All of Fast, plus a written summary, a forecast suggestion and answers to your questions",
              "where": "Everything stays on this PC", "speed": "1 to 4 minutes", "needs": "About 1 GB download, one time"},
    "cloud": {"no": 3, "name": "Cloud AI", "tag": "Adds a strong online AI with a free key.", "adds": "All of Local AI, better written, plus a comment on each warning sign",
              "where": "Short extracts go to the AI provider", "speed": "20 seconds to 2 minutes", "needs": "Internet and a free key"},
}
PROVIDERS = {
    "groq": {"name": "Groq", "base": "https://api.groq.com/openai/v1", "model": "openai/gpt-oss-20b", "key_page": "https://console.groq.com/keys"},
    "gemini": {"name": "Google Gemini", "base": "https://generativelanguage.googleapis.com/v1beta/openai", "model": "gemini-flash-latest",
               "key_page": "https://aistudio.google.com/apikey"},
    "openrouter": {"name": "OpenRouter", "base": "https://openrouter.ai/api/v1", "model": "meta-llama/llama-3.3-70b-instruct:free",
                   "key_page": "https://openrouter.ai/keys"},
}
OLD_NAMES = {"ai": "local", "api": "cloud"}


def parser(path=None):
    path = Path(path or CFG)
    if path == CFG and not CFG.exists() and (ROOT / "config.example.ini").exists():
        shutil.copy(ROOT / "config.example.ini", CFG)
    cp = configparser.ConfigParser(interpolation=None)
    cp.read(path, encoding="utf-8-sig")
    return cp


def ai_settings(cp, version):
    """Connection settings for one version. Also understands the [ai] section of older config files."""
    g = lambda s, k, d="": cp.get(s, k, fallback=d).strip()
    if version == "local":
        return {"enabled": True, "version": "local", "api_base": g("local_ai", "api_base") or f"http://127.0.0.1:{LOCAL_PORT}/v1",
                "model": g("local_ai", "model") or "qwen2.5:1.5b", "api_key": "", "timeout": g("local_ai", "timeout") or "240", "provider": "this PC"}
    if version == "cloud":
        key, prov, model, base = g("cloud_ai", "api_key"), g("cloud_ai", "provider", "groq").lower(), g("cloud_ai", "model"), g("cloud_ai", "api_base")
        old = g("ai", "api_base")
        if not key and g("ai", "api_key") and "localhost" not in old and "127.0.0.1" not in old:
            key, model, base = g("ai", "api_key"), g("ai", "model"), old
            prov = next((p for p, v in PROVIDERS.items() if v["base"] == old.rstrip("/")), prov)
        p = PROVIDERS.get(prov, PROVIDERS["groq"])
        return {"enabled": True, "version": "cloud", "api_base": base or p["base"], "model": model or p["model"], "api_key": key,
                "timeout": g("cloud_ai", "timeout") or "90", "provider": p["name"]}
    return {"enabled": False, "version": "fast", "api_base": "", "model": "", "api_key": "", "timeout": "60", "provider": ""}


def load(path=None, version=None):
    cp = parser(path)
    g = lambda s, k, d="": cp.get(s, k, fallback=d).strip()
    v = (version or g("general", "version") or g("general", "mode") or "fast").lower()
    v = OLD_NAMES.get(v, v)
    if v not in VERSIONS:
        v = "fast"
    return {
        "version": v, "prefer": g("general", "prefer", "consolidated"), "ocr": g("general", "ocr", "auto"),
        "tessdata": g("general", "tessdata"), "pages": g("general", "pages"), "ai": ai_settings(cp, v),
        "val": {k: float(g("valuation", k)) for k in ("rf", "beta", "erp", "kd", "we", "g") if g("valuation", k, "auto").lower() not in ("", "auto")},
        "price": g("valuation", "reference_price"), "shares_override": g("valuation", "shares_override"),
    }


def save(section, key, value):
    """Change one setting in config.ini and keep every comment."""
    parser()
    value = " ".join(str(value).split())                # one line only
    lines = CFG.read_text(encoding="utf-8-sig").splitlines() if CFG.exists() else []
    out, sec, done = [], None, False
    for ln in lines:
        s = ln.strip()
        if s.startswith("[") and s.endswith("]"):
            if sec == section and not done:
                out.append(f"{key} = {value}"); done = True
            sec = s[1:-1]
        elif sec == section and not done and not s.startswith(";") and s.split("=")[0].strip() == key:
            out.append(f"{key} = {value}"); done = True
            continue
        out.append(ln)
    if not done:
        if sec != section:
            out.append(f"[{section}]")
        out.append(f"{key} = {value}")
    CFG.write_text("\n".join(out) + "\n", encoding="utf-8")

"""
ai.py - tiny client for any OpenAI-compatible chat endpoint.

Works with:  Ollama (local, free)      api_base = http://localhost:11434/v1
             LM Studio (local, free)   api_base = http://localhost:1234/v1
             Groq / OpenRouter / Gemini OpenAI-compat (free tiers, need a key)
No SDK needed - just 'requests'. If the AI is down, every caller falls back safely.
"""
import json
import re
import time


STATS = []          # one entry per AI step: (step name, worked?, note) - shown to the user, so they know what AI did
WAIT_LIMIT = 75     # longest we wait for a free-tier rate limit to clear, in seconds


def _post(cfg, body):
    import requests
    http = requests.Session()
    http.trust_env = is_cloud(cfg)          # never send local traffic through an office proxy
    url = cfg.get("api_base", "http://localhost:11434/v1").rstrip("/") + "/chat/completions"
    headers = {"Content-Type": "application/json"}
    if cfg.get("api_key"):
        headers["Authorization"] = "Bearer " + cfg["api_key"]
    return http.post(url, json=body, headers=headers, timeout=int(float(cfg.get("timeout", 240))))


def is_cloud(cfg):
    return not re.search(r"//(localhost|127\.0\.0\.1)", cfg.get("api_base", "http://localhost"))


def explain(e):
    """A plain reason for a failed AI call."""
    code = getattr(getattr(e, "response", None), "status_code", None)
    return {401: "the API key was not accepted", 403: "the API key has no access", 404: "the model name was not found",
            413: "the request was too long for the free plan", 429: "the free plan's limit was reached",
            }.get(code, "could not connect" if "Connection" in type(e).__name__ else ("no answer in time" if "Timeout" in type(e).__name__ else
                        f"error {code}" if code else type(e).__name__))


def ping(cfg):
    """'' when the AI answers, otherwise the reason in plain words."""
    try:
        r = _post(cfg, {"model": cfg["model"], "max_tokens": 20, "messages": [{"role": "user", "content": "Reply with OK"}]})
        r.raise_for_status()
        return ""
    except Exception as e:
        return explain(e)


def retry_after(r):
    """Seconds the provider asks us to wait (header, or 'try again in 7.6s' in the message)."""
    try:
        return float(r.headers.get("retry-after"))
    except (TypeError, ValueError):
        m = re.search(r"try again in (?:(\d+)m)?([\d.]+)s", r.text or "")
        return (int(m.group(1) or 0) * 60 + float(m.group(2))) if m else 15.0


def chat(cfg, prompt, log, max_tokens=800, step="AI step"):
    if not cfg.get("enabled"):
        return None
    if is_cloud(cfg):
        max_tokens = max(max_tokens, 1500)   # cloud "thinking" models spend tokens on reasoning first
    body = {"model": cfg.get("model", "qwen2.5:1.5b"), "temperature": 0, "max_tokens": max_tokens,
            "messages": [{"role": "system", "content": "You are a careful financial analyst. Be concise."},
                         {"role": "user", "content": prompt}]}
    if "gpt-oss" in body["model"] and is_cloud(cfg):
        body["reasoning_effort"] = "low"     # keeps free-plan token use down
    waited = 0
    try:
        for _ in range(4):
            r = _post(cfg, body)
            if r.status_code == 400 and "reasoning_effort" in body:
                body.pop("reasoning_effort")
                continue
            if r.status_code == 429:
                wait = min(retry_after(r) + 1, 60)
                if waited + wait > WAIT_LIMIT:
                    break
                log(f"  {step}: free plan asks us to wait {wait:.0f} seconds ...")
                time.sleep(wait); waited += wait
                continue
            break
        r.raise_for_status()
        txt = r.json()["choices"][0]["message"].get("content") or ""
        txt = re.sub(r"<think>.*?</think>", "", txt, flags=re.S).strip()   # qwen3 / deepseek style thinking
        STATS.append((step, bool(txt), "" if txt else "empty answer"))
        return txt or None
    except Exception as e:
        STATS.append((step, False, explain(e)))
        log(f"  {step}: skipped, {explain(e)}")
        return None


def list_models(cfg):
    """Ask the endpoint which models it offers (OpenAI-style GET /models)."""
    import requests
    url = cfg.get("api_base", "").rstrip("/") + "/models"
    headers = {"Authorization": "Bearer " + cfg["api_key"]} if cfg.get("api_key") else {}
    r = requests.get(url, headers=headers, timeout=20)
    r.raise_for_status()
    return [m.get("id", "").replace("models/", "") for m in r.json().get("data", [])]


def chat_json(cfg, prompt, log, max_tokens=800, step="AI step"):
    txt = chat(cfg, prompt + "\nReply with JSON only.", log, max_tokens, step)
    if not txt:
        return None
    m = re.search(r"\{.*\}", txt, re.S)
    if not m:
        return None
    try:
        return json.loads(m.group(0))
    except json.JSONDecodeError:
        try:
            return json.loads(re.sub(r",\s*}", "}", m.group(0).replace("'", '"')))
        except Exception:
            return None


def suggest_assumptions(cfg, hist_summary, log):
    prompt = ("Figures of a company (fractions: 0.12 means 12%):\n" + hist_summary +
              "\n\nSuggest a careful 5-year base case for revenue growth and gross margin. Growth should fade toward 3-8%. "
              "Gross margin should stay close to the last actual unless the history shows a clear trend. "
              'Return JSON: {"growth":[5 numbers],"gross_margin":[5 numbers],"reason":"one plain sentence"}.')
    return chat_json(cfg, prompt, log, max_tokens=300, step="Forecast suggestion")


def _numbers(text):
    return {float(x.replace(",", "")) for x in re.findall(r"\d[\d,]*(?:\.\d+)?", text)}


_N = r"(-?\d[\d,]*(?:\.\d+)?)"
_UP = r"\b(?:up|rose|rise|rising|increas\w*|grew|grow\w*|improv\w*|higher|climb\w*)\b"
_DOWN = r"\b(?:down|fell|fall\w*|decreas\w*|declin\w*|drop\w*|lower|shr[aiu]nk\w*)\b"


def _wrong_way(s):
    """True when a sentence says 'up' for a figure that went down, or the reverse."""
    num = lambda x: float(x.replace(",", ""))
    for word, sign in ((_UP, 1), (_DOWN, -1)):
        for m in re.finditer(word + r"[^.;]{0,60}?\bfrom\D{0,12}?" + _N + r"(?:(?!\d)[^;]){0,25}?\bto\D{0,12}?" + _N, s, re.I):      # rose from A to B
            if (num(m.group(2)) - num(m.group(1))) * sign < 0:
                return True
        for m in re.finditer(word + r"\s+to\D{0,3}" + _N + r"\D{0,12}?\bfrom\D{0,12}?" + _N, s, re.I):             # rose to B from A
            if (num(m.group(1)) - num(m.group(2))) * sign < 0:
                return True
        for m in re.finditer(_N + r"(?:(?!\d)[^;]){0,40}?" + word + r"\s+from\D{0,12}?" + _N + r"(?!.{0,30}\bto\s+\D{0,3}\d)", s, re.I):          # B, up from A
            if (num(m.group(1)) - num(m.group(2))) * sign < 0:
                return True
    return False


def memo(cfg, facts, log):
    """Plain-language summary. Any sentence with a number that is not in the facts is removed."""
    prompt = ("Rewrite these findings as a summary for a busy business owner: 5 to 7 short plain sentences, no headings, no bullets, no markdown. "
              "Start with the overall picture, then the main strength, the main concern and one thing to watch. "
              "Copy numbers exactly as they appear. Do not calculate anything and do not add facts.\n\n" + facts)
    txt = chat(cfg, prompt, log, max_tokens=400, step="Written summary")
    if not txt:
        return None
    txt = re.sub(r"[*#`_]+", "", txt)
    ok = _numbers(facts) | {float(i) for i in range(0, 13)}
    keep = [x.strip() for x in re.split(r"(?<=[.!?])\s+", " ".join(txt.split())) if x.strip()]
    good = [x for x in keep if x[-1] in ".!?" and not _wrong_way(x) and not re.search(r"governance|warning|red flag|audit", x, re.I) and all(any(abs(n - k) < 1e-9 for k in ok) for n in _numbers(x))]
    if len(good) < len(keep):
        log(f"  Written summary: {len(keep) - len(good)} sentence(s) removed because they did not match the results")
    if not good:
        STATS[-1] = ("Written summary", False, "numbers did not match, so it was not used")
        return None
    return " ".join(good[:8])


def answer(cfg, question, passages, log):
    """Answer a question from passages of the report. passages = [(page, text)]"""
    ctx = "\n\n".join(f"[p. {p}] {t}" for p, t in passages)
    return chat(cfg, "Answer the question using only these extracts from a company's annual report. Use at most 5 short sentences. "
                "After each fact write its page like [p. 12]. If the extracts do not answer it, say: The extracts do not answer this.\n\n"
                f"Extracts:\n{ctx}\n\nQuestion: {question}", log, max_tokens=350, step="Question")


def pick_model(cfg):
    """Model names get retired. Choose a suitable one from what the provider offers today."""
    try:
        names = list_models(cfg)
    except Exception:
        return None
    bad = ("embed", "vision", "tts", "image", "whisper", "guard", "audio", "live", "robotics")
    for want in ("gpt-oss-20b", "gpt-oss", "flash-lite", "flash", ":free", "llama", "gemma", "qwen", "mistral"):
        for n in names:
            if want in n.lower() and not any(b in n.lower() for b in bad) and n != cfg["model"]:
                return n
    return None


def connect(cfg):
    """Test the cloud AI; repairs an outdated model name. Returns (problem or '', model that works)."""
    if not cfg.get("api_key"):
        return "no key has been saved", cfg["model"]
    problem = ping(cfg)
    if problem and ("model name" in problem or "error 400" in problem):
        new = pick_model(cfg)
        if new:
            cfg = dict(cfg, model=new)
            problem = ping(cfg)
    return problem, cfg["model"]

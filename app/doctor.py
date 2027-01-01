"""
doctor.py - checks the whole installation, repairs what it can, writes logs/doctor_report.txt

  python doctor.py check
"""
import os
import platform
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
REPORT = []


def say(status, msg, fix=""):
    line = {"OK": "[ OK ]", "FIX": "[FIXED]", "WARN": "[WARN]", "FAIL": "[FAIL]", "INFO": "[INFO]"}[status] + f" {msg}" + (f"\n        -> {fix}" if fix else "")
    REPORT.append(line)
    print("  " + line, flush=True)


def ram_gb():
    """(total, free) memory in GB"""
    try:
        if os.name == "nt":
            import ctypes

            class MS(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong)] + [(n, ctypes.c_ulonglong) for n in ("total", "free", "a", "b", "c", "d", "e")]
            m = MS(); m.dwLength = ctypes.sizeof(MS)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
            return m.total / 2**30, m.free / 2**30
        with open("/proc/meminfo") as f:
            d = {x.split(":")[0]: int(x.split()[1]) for x in f}
        return d["MemTotal"] / 2**20, d["MemAvailable"] / 2**20
    except Exception:
        return None, None


def packages():
    bad = []
    for mod in ("pymupdf", "openpyxl", "requests"):
        try:
            __import__(mod)
        except Exception:
            bad.append(mod)
    if not bad:
        return say("OK", "The three packages work")
    r = subprocess.run([sys.executable, "-m", "pip", "install", "--no-cache-dir", "--force-reinstall", "-r", str(HERE / "requirements.txt")], capture_output=True)
    if r.returncode == 0:
        say("FIX", f"Installed again: {', '.join(bad)}")
    else:
        say("FAIL", f"Could not install {', '.join(bad)}", "Check the internet. On office Wi-Fi, try a mobile hotspot once")


def local_version(c):
    import ai
    import local_ai
    import settings
    model = settings.ai_settings(c, "local")["model"]
    if not local_ai.has_model(model):
        return say("INFO", "Version 2, Local AI: not set up yet", "Optional. Open 2_LOCAL_AI.bat and press 'Set up Local AI'")
    mine = not local_ai.up()
    t = time.time()
    problem = ai.ping(settings.ai_settings(c, "local")) if local_ai.start() else "the AI engine did not start"
    if problem:
        say("FAIL", f"Version 2, Local AI: {problem}", "Open 2_LOCAL_AI.bat and press 'Check or change it'. Close Chrome tabs if memory is low. Details: logs\\local_ai.log")
    else:
        say("OK", f"Version 2, Local AI: {model} answered in {time.time() - t:.0f} s")
    if mine:
        local_ai.stop()


def cloud_version(c):
    import ai
    import settings
    a = settings.ai_settings(c, "cloud")
    if not a["api_key"]:
        return say("INFO", "Version 3, Cloud AI: no key saved yet", "Optional. Open 3_CLOUD_AI.bat and add a free key")
    problem, model = ai.connect(a)
    if problem:
        say("WARN" if "limit" in problem else "FAIL", f"Version 3, Cloud AI ({a['provider']}): {problem}",
            "Wait a few minutes and try again" if "limit" in problem else "Check the internet, or open 3_CLOUD_AI.bat and paste the key again")
    elif model != a["model"]:
        settings.save("cloud_ai", "model", model)
        say("FIX", f"Version 3, Cloud AI: the old model name was retired. Now using {model}")
    else:
        say("OK", f"Version 3, Cloud AI: {model} on {a['provider']} answers")


def check():
    print("=" * 66 + "\n  Checking FinAgent\n" + "=" * 66)
    say("INFO", f"{platform.platform()}, Python {platform.python_version()}")
    packages()
    import settings
    free = shutil.disk_usage(ROOT).free / 1e9
    say("OK" if free > 4 else "WARN", f"Free disk space: {free:.0f} GB", "" if free > 4 else "Local AI needs about 4 GB. Free some space")
    for d in ("input", "output", "logs"):
        try:
            (ROOT / d).mkdir(exist_ok=True)
            (ROOT / d / ".w").write_text("x"); (ROOT / d / ".w").unlink()
        except OSError:
            say("FAIL", f"Cannot write to the {d} folder", "Move the FinAgent folder to Documents or Desktop")
    if len(str(ROOT)) > 120:
        say("WARN", "The folder path is very long", "Move the folder to C:\\FinAgent")
    total, avail = ram_gb()
    if total:
        say("INFO", f"Memory: {total:.0f} GB, {avail:.1f} GB free now" + ("" if avail > 2.5 else ". Close other apps before using Local AI"))
    try:
        c = settings.parser(); settings.load()
        say("OK", "config.ini can be read")
    except Exception as e:
        bak = settings.CFG.with_name("config.broken.ini")
        settings.CFG.replace(bak)
        c = settings.parser()
        say("FIX", f"config.ini was damaged ({type(e).__name__}). A fresh one was made; the old one is {bak.name}")
    try:
        from extract import configure_ocr
        say("OK" if configure_ocr("auto", "") else "INFO", "Scanned pages can be read" if configure_ocr("auto", "") else "Scanned pages cannot be read", "" if configure_ocr("auto", "") else "Only needed for scanned reports: app\\add_ocr.bat")
    except Exception as e:
        say("FAIL", f"A program file is damaged: {type(e).__name__}", "Extract the FinAgent zip again over this folder")
    r = subprocess.run([sys.executable, str(HERE / "selftest.py"), "--fast", "--india"], capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode == 0:
        say("OK", "Version 1, Fast: three sample reports were read correctly")
    else:
        say("FAIL", "Version 1, Fast: the test on sample reports failed", "Send logs\\doctor_report.txt to the person who helps you")
        REPORT.append((r.stdout or "")[-3000:] + "\n" + (r.stderr or "")[-3000:])
    for fn in (local_version, cloud_version):
        try:
            fn(c)
        except Exception as e:
            say("FAIL", f"{fn.__name__}: {type(e).__name__}", "Run FIX_PROBLEMS.bat again")
    fails = sum(x.startswith("[FAIL]") for x in REPORT)
    print("=" * 66 + "\n  RESULT: " + ("everything looks good" if not fails else f"{fails} problem(s). Read the lines that start with ->") + "\n" + "=" * 66)
    (ROOT / "logs" / "doctor_report.txt").write_text("\n".join(REPORT), encoding="utf-8")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(check())

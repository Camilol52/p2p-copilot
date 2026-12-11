"""Opens the whole app with one double click (used by "P2P Copilot.bat").

Starts what is missing and reuses what already runs: Ollama (the local AI), the API with its database, and the
web page. Then opens the browser. Everything listens on 127.0.0.1 only. Pressing Enter, or closing the window,
turns off what this window turned on, and stops the database cleanly so the next start is fast.
"""
from __future__ import annotations

import ctypes
import json
import locale
import os
import shutil
import socket
import subprocess
import sys
import time
import urllib.request
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web"
LOGS = ROOT / "var" / "logs"
API_URL, WEB_URL, OLLAMA_URL = "http://127.0.0.1:8000", "http://127.0.0.1:3010", "http://127.0.0.1:11434"
HIDDEN = 0x08000000 if os.name == "nt" else 0  # CREATE_NO_WINDOW: own hidden console, survives our window closing
started: list[subprocess.Popen] = []
started_api = False


def _spanish() -> bool:
    if os.name == "nt":
        return locale.windows_locale.get(ctypes.windll.kernel32.GetUserDefaultUILanguage(), "").startswith("es")
    return (locale.getlocale()[0] or "").startswith("es")


ES = _spanish()


def say(en: str, es: str) -> None:
    print("  " + (es if ES else en), flush=True)


def fail(en: str, es: str) -> None:
    say(en, es)
    stop()
    input("\n  Enter...")
    raise SystemExit(1)


def fetch(url: str, timeout: float = 3) -> str | None:
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            return r.read().decode("utf-8", "replace")
    except Exception:
        return None


def busy(port: int) -> bool:
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", port)) == 0


def api_ready() -> bool:
    try:
        return bool(json.loads(fetch(API_URL + "/api/health", 8) or "{}").get("local_only"))
    except ValueError:
        return False


def web_ready() -> bool:
    return "P2P Copilot" in (fetch(WEB_URL, 20) or "")


def run(name: str, cmd: list[str], cwd: Path) -> subprocess.Popen:
    LOGS.mkdir(parents=True, exist_ok=True)
    log = open(LOGS / f"{name}.log", "w", encoding="utf-8")
    p = subprocess.Popen(cmd, cwd=cwd, stdin=subprocess.DEVNULL, stdout=log, stderr=log, creationflags=HIDDEN)
    started.append(p)
    return p


def wait(check, process: subprocess.Popen | None, seconds: float) -> bool:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if check():
            return True
        if process and process.poll() is not None:
            return False
        time.sleep(0.6)
    return False


def stop() -> None:
    global started_api
    while started:
        p = started.pop()
        if p.poll() is None:
            p.terminate()
    if started_api:
        started_api = False
        try:
            import pgserver
            ctl = next((Path(pgserver.__file__).parent / "pginstall" / "bin").glob("pg_ctl*"))
            subprocess.run([str(ctl), "stop", "-m", "fast", "-D", str(ROOT / "var" / "pg")], creationflags=HIDDEN,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=20)
        except Exception:
            pass  # Postgres recovers by itself on the next start


def start_ollama() -> None:
    if fetch(OLLAMA_URL):
        return
    local = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Ollama" / "ollama.exe"
    exe = shutil.which("ollama") or (str(local) if local.exists() else None)
    if not exe:
        say("Ollama is not installed: everything works except the copilot and PDF reading. https://ollama.com",
            "Ollama no está instalado: todo funciona menos el copiloto y la lectura de PDF. https://ollama.com")
        return
    say("Waking up the local AI...", "Despertando la IA local...")
    if not wait(lambda: fetch(OLLAMA_URL), run("ollama", [exe, "serve"], ROOT), 40):
        say("The AI did not answer yet; the rest of the app will work.", "La IA aún no responde; el resto de la app funcionará.")


def start_api() -> None:
    global started_api
    if api_ready():
        return
    if busy(8000):
        # it may be this same app still starting
        if not wait(api_ready, None, 25):
            fail("Port 8000 is used by another program. Close it and try again.", "Otro programa está usando el puerto 8000. Ciérralo e inténtalo de nuevo.")
        return
    say("Opening the database...", "Abriendo la base de datos...")
    started_api = True
    if not wait(api_ready, run("api", [sys.executable, "-m", "p2p.cli", "serve"], ROOT), 180):
        fail(f"The engine could not start. Details: {LOGS / 'api.log'}", f"El motor no pudo arrancar. Detalles: {LOGS / 'api.log'}")


def needs_build() -> bool:
    done = WEB / ".next" / "BUILD_ID"
    if not done.exists():
        return True
    sources = [WEB / "package.json", *(f for d in ("app", "components", "lib") for f in (WEB / d).rglob("*") if f.is_file())]
    return max(f.stat().st_mtime for f in sources) > done.stat().st_mtime


def start_web() -> None:
    if busy(3010):
        if not wait(web_ready, None, 40):
            fail("Port 3010 is used by another program. Close it and try again.", "Otro programa está usando el puerto 3010. Ciérralo e inténtalo de nuevo.")
        return
    node = shutil.which("node")
    if not node:
        fail("Node.js is missing. Install it from https://nodejs.org", "Falta Node.js. Instálalo desde https://nodejs.org")
    if not (WEB / "node_modules").exists():
        say("Installing the page (only the first time)...", "Instalando la página (solo la primera vez)...")
        subprocess.run([shutil.which("npm"), "ci"], cwd=WEB, check=True)
    next_cli = str(WEB / "node_modules" / "next" / "dist" / "bin" / "next")
    if needs_build():
        say("Preparing the page (only after changes, about 30 s)...", "Preparando la página (solo cuando hay cambios, unos 30 s)...")
        LOGS.mkdir(parents=True, exist_ok=True)
        with open(LOGS / "build.log", "w", encoding="utf-8") as log:
            if subprocess.run([node, next_cli, "build"], cwd=WEB, stdout=log, stderr=log).returncode:
                fail(f"The page could not be prepared. Details: {LOGS / 'build.log'}", f"No se pudo preparar la página. Detalles: {LOGS / 'build.log'}")
    say("Opening the page...", "Abriendo la página...")
    if not wait(web_ready, run("web", [node, next_cli, "start", "-p", "3010", "-H", "127.0.0.1"], WEB), 60):
        fail(f"The page could not start. Details: {LOGS / 'web.log'}", f"La página no pudo arrancar. Detalles: {LOGS / 'web.log'}")


def main() -> None:
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")
    print("\n  P2P Copilot\n  -----------", flush=True)
    if os.name == "nt":
        ctypes.windll.kernel32.SetConsoleTitleW("P2P Copilot")
        handler_type = ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.c_uint)
        main.handler = handler_type(lambda event: (stop(), 0)[1])  # kept alive: Windows calls it when the window closes
        ctypes.windll.kernel32.SetConsoleCtrlHandler(main.handler, 1)
    if not (ROOT / "data" / "generated" / "master.json").exists():
        fail("First run this once: python -m p2p.cli setup", "Primero ejecuta una vez: python -m p2p.cli setup")
    start_ollama()
    start_api()
    start_web()
    if "--no-browser" not in sys.argv:
        webbrowser.open(WEB_URL)
    say(f"Ready: {WEB_URL}", f"Lista: {WEB_URL}")
    if not started:
        say("It was already open in another window.", "Ya estaba abierta en otra ventana.")
        time.sleep(3)
        return
    print()
    say("Leave this window open while you use the app.", "Deja esta ventana abierta mientras usas la app.")
    say("To turn it off, press Enter or close this window.", "Para apagarla, pulsa Enter o cierra esta ventana.")
    try:
        input()
    except (EOFError, KeyboardInterrupt):
        pass
    say("Turning off...", "Apagando...")
    stop()


if __name__ == "__main__":
    main()

"""Record the product tour used in the portfolio: the real app, driven step by step, with a visible cursor.

    python scripts/record_tour.py <out_folder> [es|en] [pc|cel]

Needs the app running, on the demo company and with no company of its own. It creates an invented coffee shop from the
template, walks through 8 screens, and leaves the app as it was. Waits for the model are cut in the edit, never faked:
every answer in the video is what the app returned in that take.
"""
import base64
import io
import json
import math
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from openpyxl import load_workbook
from PIL import Image
from playwright.sync_api import sync_playwright
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
WEB, API, H = "http://127.0.0.1:3010", "http://127.0.0.1:8000", {"X-User": "ap_clerk"}
FPS = 30

T = {
    "es": dict(locale="es-CO", name="Café La Esquina", company_ph="Mi empresa", load="Cargar mi empresa", loaded="Cargada:", see="Ver el resumen",
               invoices="Facturas", planning="Planeación", approvals="Aprobaciones", contracts="Contratos", copilot="Copiloto", reports="Reportes",
               drafts="Crear borradores", approve="Aprobar", ask_c="Pregúntale a los contratos", q_c="¿Cómo se puede terminar el contrato?", wait_c="Leyendo los contratos…",
               ready="Listo:", ask="Pregunta sobre facturas", q="¿Qué productos se pueden agotar?", wait="Trabajando en local…", profit="Ventas y ganancias",
               pdf="Arriendo local 204.pdf", results="Resultados", contract=(
                   "CONTRATO DE ARRENDAMIENTO DE LOCAL COMERCIAL entre Inversiones Robledo S.A.S. y Café La Esquina, firmado en Bogotá el 3 de marzo de 2025.",
                   "PRIMERA. OBJETO: El arrendador entrega en arriendo el local 204 del Centro Comercial Los Cerros para la venta de café al público.",
                   "SEGUNDA. CANON: El canon mensual es de $3.450.000, pagadero dentro de los primeros 5 días calendario de cada mes.",
                   "TERCERA. MORA: El retraso en el pago causa una penalidad del 2,5 % mensual sobre el saldo pendiente.",
                   "CUARTA. TERMINACIÓN: Cualquiera de las partes puede terminar el contrato con un aviso escrito de 90 días.")),
    "en": dict(locale="en-US", name="Corner Coffee", company_ph="My company", load="Load my company", loaded="Loaded:", see="See the summary",
               invoices="Invoices", planning="Planning", approvals="Approvals", contracts="Contracts", copilot="Copilot", reports="Reports",
               drafts="Create draft", approve="Approve", ask_c="Ask the contracts", q_c="How can the contract be terminated?", wait_c="Reading the contracts…",
               ready="Ready:", ask="Ask about invoices", q="Which products may run out?", wait="Working locally…", profit="Sales and profit",
               pdf="Lease unit 204.pdf", results="Results", contract=(
                   "COMMERCIAL LEASE AGREEMENT between Robledo Investments and Corner Coffee, signed in Bogota on March 3, 2025.",
                   "Section 1. PURPOSE: The landlord leases unit 204 of Los Cerros Mall for selling coffee to the public.",
                   "Section 2. RENT: The monthly rent is COP 3,450,000, payable within the first 5 calendar days of each month.",
                   "Section 3. LATE PAYMENT: Late payment causes a penalty of 2.5% per month on the outstanding balance.",
                   "Section 4. TERMINATION: Either party may terminate this agreement with 90 days of written notice.")),
}

CURSOR = """
window.__boot = (touch) => {
  if (document.getElementById('__cur')) return;
  const c = document.createElement('div'); c.id = '__cur';
  c.style.cssText = 'position:fixed;left:0;top:0;z-index:2147483647;pointer-events:none;will-change:transform';
  c.innerHTML = touch ? '<div style="width:34px;height:34px;margin:-17px 0 0 -17px;border-radius:50%;background:rgba(10,10,12,.28);border:2px solid rgba(255,255,255,.9);box-shadow:0 2px 10px rgba(0,0,0,.25)"></div>'
    : '<svg width="26" height="30" viewBox="0 0 26 30" style="filter:drop-shadow(0 2px 4px rgba(0,0,0,.35))"><path d="M3 2 L3 23 L8.6 18 L12.2 26.4 L16 24.8 L12.4 16.6 L20 16.2 Z" fill="#0b0b0c" stroke="#fff" stroke-width="1.8" stroke-linejoin="round"/></svg>';
  document.documentElement.appendChild(c); window.__p = [innerWidth * .62, innerHeight * .6]; c.style.transform = `translate(${__p[0]}px,${__p[1]}px)`;
};
const __ease = (u) => u < .5 ? 4*u*u*u : 1 - Math.pow(-2*u + 2, 3) / 2;
window.__move = (x, y, ms) => new Promise((ok) => { const c = document.getElementById('__cur'), [a, b] = __p, t0 = performance.now();
  const f = (t) => { const u = Math.min(1, Math.max(0, (t - t0) / ms)), k = __ease(u); __p = [a + (x-a)*k, b + (y-b)*k]; c.style.transform = `translate(${__p[0]}px,${__p[1]}px)`; u < 1 ? requestAnimationFrame(f) : ok(); }; requestAnimationFrame(f); });
window.__tap = () => { const d = document.createElement('div'); d.style.cssText = `position:fixed;left:${__p[0]-22}px;top:${__p[1]-22}px;width:44px;height:44px;border-radius:50%;border:3px solid #0a84ff;z-index:2147483646;pointer-events:none`;
  document.documentElement.appendChild(d); d.animate([{transform:'scale(.3)',opacity:.9},{transform:'scale(1.25)',opacity:0}], {duration:480,easing:'ease-out'}).onfinish = () => d.remove(); };
window.__scroll = (y, ms) => new Promise((ok) => { const a = scrollY, b = Math.max(0, Math.min(y, document.documentElement.scrollHeight - innerHeight)), t0 = performance.now();
  if (Math.abs(b-a) < 4) return ok(); const f = (t) => { const u = Math.min(1, Math.max(0, (t - t0) / ms)); scrollTo({top: a + (b-a)*__ease(u), behavior: 'instant'}); u < 1 ? requestAnimationFrame(f) : ok(); }; requestAnimationFrame(f); });
"""


def wrong_invoice(book: bytes) -> bytes:
    """An electronic invoice for order OC-005 that charges 5 units too many and 10% over the agreed price."""
    from tests.test_company import invoice
    rows = [r for r in load_workbook(io.BytesIO(book), read_only=True).worksheets[3].iter_rows(min_row=2, values_only=True) if r[0] == "OC-005"]
    return invoice(rows, "FV-2087", extra=5, price=1.1)


class Take:
    def __init__(self, page, phone: bool, w: int, h: int):
        self.g, self.phone, self.w, self.h = page, phone, w, h
        self.frames, self.cam, self.cuts, self.chapters = [], [], [], []
        page.evaluate(CURSOR)
        page.evaluate("t => __boot(t)", phone)
        page.evaluate("() => { document.documentElement.spellcheck = false }")
        self.cdp = page.context.new_cdp_session(page)
        self.cdp.on("Page.screencastFrame", self._frame)

    def _frame(self, e):
        self.frames.append((e["metadata"]["timestamp"], base64.b64decode(e["data"])))
        self.cdp.send("Page.screencastFrameAck", {"sessionId": e["sessionId"]})

    def _cast(self):
        self.cdp.send("Page.startScreencast", {"format": "jpeg", "quality": 92, "maxWidth": 4000, "maxHeight": 4000, "everyNthFrame": 1})

    def start(self):
        self._cast()
        self.hold(0.6)
        self.wide()

    def stop(self):
        self.cdp.send("Page.stopScreencast")
        self.end = time.time()

    def hold(self, s: float):
        self.g.wait_for_timeout(int(s * 1000))

    def chapter(self, key: str):
        self.chapters.append((time.time(), key))

    def wide(self):
        self.cam.append((time.time(), self.w / 2, self.h / 2, 1.0))

    def look(self, loc, zoom: float = 1.35):
        if self.phone:
            return
        b = loc.bounding_box()
        zoom = min(zoom, self.w / (b["width"] + 40), max(1.0, self.h / (b["height"] + 40)))
        self.cam.append((time.time(), b["x"] + b["width"] / 2, b["y"] + b["height"] / 2, max(1.0, zoom)))

    def bring(self, loc, at: float = 0.5, ms: int = 800, force: bool = False):
        b = loc.bounding_box()
        if force or b["y"] < 70 or b["y"] + min(b["height"], 80) > self.h - 70:
            self.g.evaluate("([y, ms]) => __scroll(scrollY + y, ms)", [b["y"] - self.h * at + min(b["height"], 80) / 2, ms])

    def top(self, loc, off: int = 24, ms: int = 900):
        self.g.evaluate("([y, ms]) => __scroll(scrollY + y, ms)", [loc.bounding_box()["y"] - off, ms])

    def move(self, loc, ms: int = 650, fx: float = 0.5, fy: float = 0.5):
        b = loc.bounding_box()
        x, y = b["x"] + b["width"] * fx, b["y"] + b["height"] * fy
        self.g.evaluate("([x, y, ms]) => __move(x, y, ms)", [x, y, ms])
        return x, y

    def tap(self, loc, click: bool = True, ms: int = 650, fx: float = 0.5):
        self.bring(loc)
        x, y = self.move(loc, ms, fx)
        self.g.evaluate("() => __tap()")
        if click:
            self.g.mouse.click(x, y)
        self.hold(0.15)

    def nav(self, name: str):
        self.wide()
        if self.phone:
            self.g.evaluate("() => __scroll(0, 500)")
            chip = self.g.locator("main nav:visible, header nav:visible").get_by_role("button", name=name, exact=True).first
            chip.evaluate("e => e.scrollIntoView({behavior: 'smooth', inline: 'center', block: 'nearest'})")
            self.hold(0.45)
            self.tap(chip)
        else:
            self.tap(self.g.locator("aside nav").get_by_role("button", name=name, exact=True), fx=0.35)
        self.g.evaluate("() => __scroll(0, 1)")

    def cut_until(self, hidden, show: float = 1.3, timeout: int = 240000):
        """Show the wait for a moment, then cut straight to the result."""
        self.hold(show)
        a = time.time()
        self.cdp.send("Page.stopScreencast")     # drawing 60 frames a second slows the model down
        hidden.wait_for(state="hidden", timeout=timeout)
        self._cast()
        self.hold(0.25)
        b = time.time()
        if b - a > 0.5:
            self.cuts.append((a, b + 0.05))


def tour(s: Take, t: dict, book: bytes):
    g = s.g
    files = lambda sel: g.locator(f"main input[type=file]{sel}")  # noqa: E731

    s.chapter("datos")
    name = g.get_by_placeholder(t["company_ph"]).last
    s.tap(name)
    g.keyboard.type(t["name"], delay=45)
    zone = files("[accept*=xlsx]").locator("xpath=..")
    s.bring(zone, 0.55)
    s.look(zone, 1.45)
    s.tap(zone, click=False)
    files("[accept*=xlsx]").set_input_files({"name": t["name"] + ".xlsx", "mimeType": "application/octet-stream", "buffer": book})
    s.hold(0.7)
    s.tap(g.get_by_role("button", name=t["load"]))
    a = time.time() + 1.0
    done = g.get_by_text(t["loaded"])
    done.wait_for(timeout=90000)
    if time.time() - a > 0.5:
        s.cuts.append((a, time.time()))
    s.wide()
    s.bring(done, 0.5, 700, True)
    s.hold(1.3)

    s.tap(g.get_by_role("button", name=t["see"]))
    s.chapter("resumen")
    g.evaluate("() => __scroll(0, 1)")
    s.hold(0.9)
    report = g.locator("main .card:visible, main .glass-strong:visible").filter(has_text="COP").first
    if s.phone:
        s.top(report, 20, 700)
    s.look(report, 1.3)
    s.hold(1.7)
    s.wide()
    chart = g.locator("main svg:visible").filter(has=g.locator("linearGradient")).first
    if chart.count():
        s.bring(chart, 0.28, 900, True)
        b = chart.bounding_box()
        x0, y = b["x"] + b["width"] * 0.2, b["y"] + b["height"] * 0.5
        g.evaluate("([x, y]) => __move(x, y, 500)", [x0, y])
        for k in range(26):
            x = x0 + b["width"] * 0.62 * k / 25
            g.mouse.move(x, y)
            g.evaluate("([x, y]) => __move(x, y, 45)", [x, y])
        s.hold(0.5)
        g.mouse.move(2, 2)

    s.nav(t["invoices"])
    s.chapter("facturas")
    s.hold(0.7)
    zone = files("[accept*=xml]").first.locator("xpath=..")
    s.tap(zone, click=False)
    files("[accept*=xml]").first.set_input_files({"name": "FV-2087.xml", "mimeType": "text/xml", "buffer": wrong_invoice(book)})
    res = g.get_by_text("FV-2087").first
    res.wait_for(timeout=60000)
    s.hold(0.5)
    box = res.locator("xpath=ancestor::section[1]")
    s.bring(res, 0.35, 700)
    s.look(res, 1.45)
    s.move(box, 600, 0.6, 0.5)
    s.hold(2.6)

    s.nav(t["planning"])
    s.chapter("planeacion")
    s.hold(1.2)
    rows = g.locator("main table:visible tbody tr")
    s.bring(rows.nth(1), 0.62 if not s.phone else 0.75, 900, True)
    s.tap(rows.nth(1), fx=0.3)
    s.hold(1.1)
    make = g.get_by_role("button", name=t["drafts"]).first
    s.bring(make, 0.2, 700, True)
    s.tap(make)
    s.hold(1.7)

    s.nav(t["approvals"])
    s.chapter("aprobaciones")
    s.hold(0.8)
    who = g.locator("header select:visible").first
    s.tap(who, click=False)
    who.select_option(index=2)
    s.hold(0.9)
    ok = g.get_by_role("button", name=t["approve"], exact=True).first
    if s.phone:
        s.bring(ok, 0.5, 700)
        ok.evaluate("e => e.scrollIntoView({behavior: 'smooth', inline: 'center', block: 'nearest'})")
        s.hold(0.7)
    s.look(ok.locator("xpath=ancestor::tr[1]"), 1.25)
    s.hold(0.4)
    s.tap(ok)
    s.hold(1.5)

    s.nav(t["contracts"])
    s.chapter("contratos")
    s.hold(0.6)
    pdf = io.BytesIO()
    st = getSampleStyleSheet()["Normal"]
    SimpleDocTemplate(pdf).build([Paragraph(x, st) for x in t["contract"]])
    zone = files("[accept*=pdf]").last.locator("xpath=..")
    s.tap(zone, click=False)
    files("[accept*=pdf]").last.set_input_files({"name": t["pdf"], "mimeType": "application/pdf", "buffer": pdf.getvalue()})
    a = time.time() + 0.7
    g.get_by_text(t["ready"]).first.wait_for(timeout=90000)
    if time.time() - a > 0.4:
        s.cuts.append((a, time.time()))
    s.hold(0.9)
    ask = g.get_by_label(t["ask_c"])
    s.tap(ask)
    s.look(ask.locator("xpath=ancestor::section[1]"), 1.3)
    g.keyboard.type(t["q_c"], delay=32)
    g.keyboard.press("Enter")
    g.wait_for_timeout(150)
    s.cut_until(g.get_by_text(t["wait_c"]))
    if s.phone:
        s.top(ask, 120, 500)
    s.hold(3.0)

    s.nav(t["copilot"])
    s.chapter("copiloto")
    s.hold(0.5)
    ask = g.get_by_placeholder(t["ask"])
    s.tap(ask)
    g.keyboard.type(t["q"], delay=32)
    g.keyboard.press("Enter")
    g.wait_for_timeout(250)
    s.cut_until(g.get_by_text(t["wait"]))
    answer = g.locator("main .glass-strong:visible").last
    s.bring(answer, 0.2, 500)
    s.look(answer, 1.3)
    s.move(answer, 700, 0.75, 0.6)
    s.hold(3.2)

    s.nav(t["reports"])
    s.chapter("reportes")
    s.hold(0.5)
    s.tap(g.get_by_role("button", name=t["profit"]).first)
    s.hold(1.2)
    pdf_button = g.locator("main .btn-primary:visible").filter(has_text="PDF").first
    s.bring(pdf_button, 0.12, 900, True)
    s.hold(0.9)
    g.evaluate("() => __scroll(scrollY + innerHeight * .62, 1300)")
    s.hold(1.3)
    s.bring(pdf_button, 0.3, 800, True)
    s.tap(pdf_button)
    s.hold(1.2)
    s.wide()
    s.hold(0.4)


def smooth(u: float) -> float:
    u = min(1.0, max(0.0, u))
    return u * u * u * (u * (6 * u - 15) + 10)


def edit(s: Take, out: Path, size: tuple[int, int], speed: float = 1.0):
    """Constant frame rate, waits removed with a short dissolve, and a camera that eases between points of interest."""
    start, cuts = s.frames[0][0] + 0.35, sorted(s.cuts)
    keep, a = [], start
    for x, y in cuts:
        keep.append((a, x))
        a = y
    keep.append((a, s.end))
    times, joins = [], []
    for x, y in keep:
        joins.append(len(times))
        times += [x + i * speed / FPS for i in range(int((y - x) * FPS / speed))]
    stamps, i = [f[0] for f in s.frames], 0
    chapters, pending = [], list(s.chapters)
    W, H_ = size
    ff = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H_}", "-r", str(FPS), "-i", "-",
                           "-c:v", "libx264", "-preset", "slow", "-crf", "27", "-pix_fmt", "yuv420p", "-movflags", "+faststart", "-an", str(out)], stdin=subprocess.PIPE)
    cam = s.cam or [(start, s.w / 2, s.h / 2, 1.0)]
    cache, last, prev = (-1, None), None, None
    for n, t in enumerate(times):
        while pending and t >= pending[0][0]:
            chapters.append({"id": pending.pop(0)[1], "t": round(n / FPS, 2)})
        while i + 1 < len(stamps) and stamps[i + 1] <= t:
            i += 1
        if cache[0] != i:
            cache = (i, Image.open(io.BytesIO(s.frames[i][1])).convert("RGB"))
        im = cache[1]
        # camera: blend sequentially from each point to the next over 0.9 s
        x, y, z = cam[0][1:]
        for ct, cx, cy, cz in cam[1:]:
            u = smooth((t - ct) / 0.9)
            if u <= 0:
                break
            x, y, z = x + (cx - x) * u, y + (cy - y) * u, math.exp(math.log(z) + (math.log(cz) - math.log(z)) * u)
        k = im.width / s.w
        w, h = s.w / z, s.h / z
        left, top = min(max(0, x - w / 2), s.w - w), min(max(0, y - h / 2), s.h - h)
        frame = im.resize(size, Image.LANCZOS, box=(left * k, top * k, min(im.width, (left + w) * k), min(im.height, (top + h) * k)))
        if n in joins[1:]:
            prev, last = last, n
        if prev is not None and isinstance(last, int) and n - last < 8:
            frame = Image.blend(prev, frame, (n - last + 1) / 8)
        elif prev is not None:
            prev, last = None, None
        ff.stdin.write(frame.tobytes())
        if prev is None:
            last = frame
    ff.stdin.close()
    ff.wait()
    return chapters, round(len(times) / FPS, 2)


def main():
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    langs = [x for x in sys.argv[2:] if x in T] or list(T)
    kinds = [x for x in sys.argv[2:] if x in ("pc", "cel")] or ["pc", "cel"]
    index = out / "capitulos.json"
    data = json.loads(index.read_text(encoding="utf-8")) if index.exists() else {}
    with sync_playwright() as p:
        api = p.request.new_context()
        ws = api.get(f"{API}/api/workspace").json()
        if ws["active"] != "demo" or ws.get("own"):
            sys.exit("The app has a company of its own loaded. This script will not touch it.")
        for lang in langs:
            t = T[lang]
            book = api.get(f"{API}/api/company/template?lang={lang}").body()
            for kind in kinds:
                phone = kind == "cel"
                w, h, dpr, size = (390, 720, 2, (720, 1330)) if phone else (1280, 800, 1.5, (1600, 1000))
                b = p.chromium.launch(channel="msedge", headless=True, args=[f"--force-device-scale-factor={dpr}"])
                cx = b.new_context(viewport={"width": w, "height": h}, device_scale_factor=dpr, locale=t["locale"], color_scheme="light", accept_downloads=True)
                g = cx.new_page()
                try:
                    g.goto(f"{WEB}/?tab=data&lang={lang}")
                    g.wait_for_timeout(3000)
                    s = Take(g, phone, w, h)
                    g.get_by_placeholder(t["company_ph"]).last.evaluate("e => scrollTo(0, e.getBoundingClientRect().top + scrollY - innerHeight * .42)")
                    g.wait_for_timeout(400)
                    s.start()
                    tour(s, t, book)
                    s.stop()
                except Exception:
                    g.screenshot(path=str(Path(tempfile.gettempdir()) / "tour_error.png"))
                    raise
                finally:
                    api.post(f"{API}/api/company/delete", headers=H)
                    b.close()
                first = Image.open(io.BytesIO(s.frames[0][1])).size
                chapters, length = edit(s, out / f"recorrido-{lang}-{kind}.mp4", size)
                data[f"{lang}-{kind}"] = {"duracion": length, "capitulos": chapters}
                index.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
                print(lang, kind, "source", first, len(s.frames), "frames ->", length, "s", [(c["id"], c["t"]) for c in chapters],
                      (out / f"recorrido-{lang}-{kind}.mp4").stat().st_size // 1024, "KB", flush=True)


if __name__ == "__main__":
    main()

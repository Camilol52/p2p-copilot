"""Draws the app icon (the same iridescent mark of the sidebar) as docs/icon.ico and the page favicon."""
import math
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
STOPS = [(125, 211, 252), (167, 139, 250), (240, 171, 252), (252, 211, 77), (134, 239, 172), (125, 211, 252)]
N = 512
img = Image.new("RGB", (N, N))
px = img.load()
for y in range(N):
    for x in range(N):
        a = (math.degrees(math.atan2(x - N / 2, N / 2 - y)) - 210) % 360 / 360 * (len(STOPS) - 1)
        i, f = int(a), a - int(a)
        px[x, y] = tuple(round(p + (q - p) * f) for p, q in zip(STOPS[i], STOPS[min(i + 1, len(STOPS) - 1)]))
big = Image.new("L", (N * 2, N * 2))
ImageDraw.Draw(big).rounded_rectangle((16, 16, N * 2 - 16, N * 2 - 16), radius=300, fill=255)
img.putalpha(big.resize((N, N), Image.LANCZOS))
for out in (ROOT / "docs" / "icon.ico", ROOT / "web" / "app" / "favicon.ico"):
    img.save(out, sizes=[(s, s) for s in (16, 32, 48, 64, 128, 256)])

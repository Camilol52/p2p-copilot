"""Capture every dashboard screen in light and dark mode into docs/img/.

Uses the Microsoft Edge already installed (Playwright channel "msedge"), so no browser is downloaded.
API on :8000 and web on :3010 must be running.  Usage: python scripts/screenshots.py [tab ...]
"""
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = "http://localhost:3010"
TABS = ["overview", "reports", "public", "invoices", "planning", "copilot", "approvals", "documents", "audit"]
OUT = Path(__file__).resolve().parents[1] / "docs" / "img"


def main(tabs: list[str]) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    errors: list[str] = []
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="msedge", headless=True)
        for mode in ("light", "dark"):
            ctx = browser.new_context(viewport={"width": 1440, "height": 900}, device_scale_factor=1,
                                      color_scheme=mode, reduced_motion="reduce", locale="en-US")
            page = ctx.new_page()
            page.on("console", lambda m: m.type == "error" and errors.append(f"{mode}: {m.text[:200]}"))
            for tab in tabs:
                page.goto(f"{BASE}/?tab={tab}", wait_until="domcontentloaded")
                page.wait_for_load_state("networkidle", timeout=8000) if tab not in ("overview",) else None
                page.wait_for_timeout(3500)
                page.screenshot(path=OUT / f"{tab}-{mode}.png", full_page=True)
                print("saved", f"{tab}-{mode}.png")
            ctx.close()
        browser.close()
    print("console errors:", len(errors))
    for e in errors[:10]:
        print("  ", e)


if __name__ == "__main__":
    main(sys.argv[1:] or TABS)

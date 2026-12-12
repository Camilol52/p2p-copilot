"""Two separate companies: the built-in demo and the one a person loads from a spreadsheet.

Each lives in its own database, so a visitor's data can never mix with the demo's figures, and deleting it removes
everything at once. The API remembers the active one in ``var/workspace.json``; tests and evaluations always start on
the demo. What used to be constants (sites, "today", company name) is asked here.
"""
from __future__ import annotations

import contextlib
import json
import os
import re
import unicodedata
from contextvars import ContextVar
from datetime import date
from decimal import Decimal

from p2p.config import settings

DEMO_DAY = date(2026, 12, 9)
DATABASES = {"demo": "p2p", "own": os.getenv("P2P_OWN_DATABASE", "p2p_own")}
STATE = settings.data_dir / os.getenv("P2P_WORKSPACE_FILE", "workspace.json")
DEMO = {"company": "Andina Home Retail", "currency": "USD", "today": DEMO_DAY.isoformat(),
        "sites": [{"code": "BOG", "en": "Bogotá", "es": "Bogotá"}, {"code": "MDE", "en": "Medellín", "es": "Medellín"},
                  {"code": "MEX", "en": "Mexico City", "es": "Ciudad de México"}]}
_ALIASES = {"cdmx": "MEX", "mexico": "MEX"}

_state: dict = {"active": "demo", "own": None}
_override: ContextVar[str | None] = ContextVar("workspace", default=None)


def load() -> None:
    """Called when the API starts."""
    try:
        saved = json.loads(STATE.read_text(encoding="utf-8"))
        own = saved.get("own")
        _state.update(own=own, active="own" if saved.get("active") == "own" and own else "demo")
    except (OSError, ValueError):
        pass


def _save() -> None:
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(_state, ensure_ascii=False, indent=1), encoding="utf-8")


def active() -> str:
    return _override.get() or _state["active"]


def database() -> str:
    return DATABASES[active()]


@contextlib.contextmanager
def using(name: str):
    """Runs a block on one company, whichever is active."""
    token = _override.set(name)
    try:
        yield
    finally:
        _override.reset(token)


def activate(name: str) -> None:
    if name == "own" and not _state["own"]:
        raise ValueError("no company data has been loaded yet")
    _state["active"] = name
    _save()


def set_own(profile: dict | None) -> None:
    """Registers (or forgets) the loaded company."""
    _state["own"] = profile
    if profile is None:
        _state["active"] = "demo"
    _save()


def own() -> dict | None:
    return _state["own"]


def profile() -> dict:
    return (_state["own"] if active() == "own" else None) or DEMO


def money() -> str:
    """Currency every total is shown in. The demo mixes countries and reports in dollars; a person's company reports in
    its own currency (its ``rate_to_usd`` values are stored relative to that currency)."""
    return profile()["currency"]


def to_usd(amount) -> Decimal:
    """Totals come in the company's currency; the approval limits are written in dollars."""
    return Decimal(str(amount)) / Decimal(str(profile().get("per_usd", 1)))


def today() -> date:
    return date.fromisoformat(profile()["today"])


def year_start() -> str:
    return f"{today().year}-01-01"


def year_end() -> str:
    return f"{today().year}-12-31"


def site_codes() -> list[str]:
    return [s["code"] for s in profile()["sites"]]


def site_name(code: str, lang: str = "en") -> str:
    return next((s[lang] for s in profile()["sites"] if s["code"] == code), code)


def plain(text: str) -> str:
    """Lower case, no accents, single spaces: how names are compared."""
    t = unicodedata.normalize("NFKD", str(text)).encode("ascii", "ignore").decode().lower()
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9]+", " ", t)).strip()


def find_site(text: str) -> str | None:
    """Site code from a code or a name, with or without accents."""
    k = plain(text)
    for s in profile()["sites"]:
        if k in (plain(s["code"]), plain(s["en"]), plain(s["es"])):
            return s["code"]
    return _ALIASES.get(k) if active() == "demo" else None


def describe_sites() -> str:
    return ", ".join(s["code"] if s["code"] == s["en"] else f"{s['code']} ({s['en']})" for s in profile()["sites"])

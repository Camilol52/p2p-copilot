"""Command line: python -m p2p.cli <command>

setup     generate data (if needed) + database + forecast + document index  (one command, ~3 min)
serve     start the API on http://127.0.0.1:8000
ingest    ingest every new invoice of the inbox
ask       ask the agent a question from the terminal
"""
from __future__ import annotations

import sys
import time


def setup(regenerate: bool = False) -> None:
    from p2p.config import settings

    t0 = time.time()
    if regenerate or not (settings.generated_dir / "master.json").exists():
        from p2p.synth.generate import main as generate
        print("1/5 generating dataset ...")
        generate()
    from p2p.db.seed import seed
    print("2/5 loading database ...")
    seed()
    from p2p.analytics.forecast import run as forecast
    print("3/5 demand forecast (backtest + model selection) ...")
    forecast()
    from p2p.rag.index import index_all
    print("4/5 indexing contracts and policies ...")
    index_all()
    print("5/5 real public procurement data (SECOP II, datos.gov.co) ...")
    try:
        from p2p.public.secop import download
        print(download())
    except Exception as e:  # offline is fine: the rest of the demo does not depend on it
        print(f"  skipped ({type(e).__name__}: {e}); run `python -m p2p.public.secop download` later")
    print(f"ready in {time.time() - t0:.0f}s")


def ingest_inbox() -> None:
    from p2p.config import settings
    from p2p.ingest.pipeline import ingest_file

    files = sorted(p for p in (settings.generated_dir / "invoices" / "inbox").rglob("*") if p.is_file())
    for f in sorted(files, key=lambda p: p.suffix != ".xml"):
        r = ingest_file(f, actor="cli")
        print(f"{f.name:45} {r['result']:16} {[e['type'] for e in r.get('exceptions', [])]}")


def main() -> None:
    cmd = sys.argv[1] if len(sys.argv) > 1 else "help"
    if cmd == "setup":
        setup(regenerate="--regenerate" in sys.argv)
    elif cmd == "serve":
        import uvicorn
        uvicorn.run("p2p.api.main:app", host="127.0.0.1", port=8000)
    elif cmd == "ingest":
        ingest_inbox()
    elif cmd == "ask":
        from p2p.agent.agent import run
        r = run(" ".join(sys.argv[2:]))
        print(r["answer"])
        print(f"\n[{r['seconds']}s, verified={r['verified']}, tools={[t['tool'] for t in r['trace']]}]")
    else:
        print(__doc__)


if __name__ == "__main__":
    main()

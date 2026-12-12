"""Put the demo back to its starting point without regenerating anything.

Removes only what a visitor created: invoices ingested from the inbox or uploaded, uploaded contracts, and purchase orders drafted in the
app (seeded orders are created by ``buyer.*``). Resolved exceptions are reopened. The audit log is never edited: the
reset itself is recorded in it.
"""
from __future__ import annotations

from p2p import workspace
from p2p.config import settings
from p2p.db.conn import audit, connection
from p2p.rag.upload import remove_contracts

_VISITOR_INVOICES = "(source_file like '%%/invoices/inbox/%%' or source_file like 'var/uploads/%%')"
_VISITOR_POS = "created_by not like 'buyer.%%'"


def reset(actor: str = "system") -> dict:
    with workspace.using("demo"), connection() as c:
        files = [r["source_file"] for r in c.execute(
            "select source_file from invoices where source_file like 'var/uploads/%%'").fetchall()]
        ids = f"select invoice_id from invoices where {_VISITOR_INVOICES}"
        c.execute(f"delete from match_exceptions where invoice_id in ({ids})")
        c.execute(f"delete from invoice_lines where invoice_id in ({ids})")
        inv = c.execute(f"delete from invoices where {_VISITOR_INVOICES}").rowcount
        c.execute(f"delete from po_lines where po_id in (select po_id from purchase_orders where {_VISITOR_POS})")
        pos = c.execute(f"delete from purchase_orders where {_VISITOR_POS}").rowcount
        reopened = c.execute("update match_exceptions set status='open' where status<>'open'").rowcount
        out = {"invoices_removed": inv, "orders_removed": pos, "contracts_removed": remove_contracts(c), "exceptions_reopened": reopened}
        audit(c, actor, "demo_reset", "database", None, out)
    uploads = (settings.data_dir / "uploads").resolve()
    for f in files:     # the uploaded copies go too
        path = (settings.root / f).resolve()
        if uploads in path.parents:
            path.unlink(missing_ok=True)
    return out

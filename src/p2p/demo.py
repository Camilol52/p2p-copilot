"""Put the demo back to its starting point without regenerating anything.

Removes only what a visitor created: invoices ingested from the inbox or uploaded, and purchase orders drafted in the
app (seeded orders are created by ``buyer.*``). Resolved exceptions are reopened. The audit log is never edited: the
reset itself is recorded in it.
"""
from __future__ import annotations

from p2p.db.conn import audit, connection

_VISITOR_INVOICES = "(source_file like '%%/invoices/inbox/%%' or source_file like 'var/uploads/%%')"
_VISITOR_POS = "created_by not like 'buyer.%%'"


def reset(actor: str = "system") -> dict:
    with connection() as c:
        ids = f"select invoice_id from invoices where {_VISITOR_INVOICES}"
        c.execute(f"delete from match_exceptions where invoice_id in ({ids})")
        c.execute(f"delete from invoice_lines where invoice_id in ({ids})")
        inv = c.execute(f"delete from invoices where {_VISITOR_INVOICES}").rowcount
        c.execute(f"delete from po_lines where po_id in (select po_id from purchase_orders where {_VISITOR_POS})")
        pos = c.execute(f"delete from purchase_orders where {_VISITOR_POS}").rowcount
        reopened = c.execute("update match_exceptions set status='open' where status<>'open'").rowcount
        out = {"invoices_removed": inv, "orders_removed": pos, "exceptions_reopened": reopened}
        audit(c, actor, "demo_reset", "database", None, out)
    return out

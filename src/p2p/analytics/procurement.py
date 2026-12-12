"""Purchase order drafting and approval. Drafts can come from the planner or the AI agent; approval is always a
person, with the role the policy requires for the amount, and never the same actor who created the draft."""
from __future__ import annotations

from decimal import Decimal

from p2p import workspace
from p2p.analytics.forecast import reorder_suggestions
from p2p.db.conn import audit, connection
from p2p.db.seed import approver_for


class ApprovalError(PermissionError):
    pass


def required_role(amount_usd: Decimal, site: str) -> str:
    """``amount_usd``: total in the currency the company reports in."""
    return approver_for(workspace.to_usd(amount_usd), site)


def draft_purchase_orders(site: str, supplier: str | None = None, created_by: str = "agent") -> list[dict]:
    """Creates one DRAFT purchase order per supplier from the reorder suggestions. Nothing is sent anywhere.
    Items already waiting in a draft for the site are skipped, so asking twice never orders twice."""
    sug = reorder_suggestions(site)
    sug = sug[(sug.suggested_qty > 0) & ~sug.in_draft]
    if supplier:
        sug = sug[sug.supplier == supplier]
    created = []
    with connection() as c:
        site_id = c.execute("select site_id from sites where code=%s", (site,)).fetchone()["site_id"]
        for sup_code, g in sug.groupby("supplier"):
            s = c.execute("select supplier_id, currency from suppliers where code=%s", (sup_code,)).fetchone()
            # highest number + 1 (counting rows repeats a number once any order is deleted); one writer at a time
            c.execute("select pg_advisory_xact_lock(hashtext('po_number'))")
            year = workspace.today().year
            n = c.execute("select coalesce(max(substring(po_number from %s)::int), 0) + 1 n from purchase_orders",
                          (f"^PO-{year}-([0-9]{{1,8}})$",)).fetchone()["n"]
            po_number = f"PO-{year}-{n:05d}"
            po_id = c.execute(
                """insert into purchase_orders(po_number, supplier_id, site_id, order_date, currency, status, created_by)
                   values (%s,%s,%s,%s,%s,'draft',%s) returning po_id""",
                (po_number, s["supplier_id"], site_id, workspace.today(), s["currency"], created_by)).fetchone()["po_id"]
            amount = Decimal(0)
            for k, r in enumerate(g.itertuples(index=False), 1):
                pid = c.execute("select product_id from products where sku=%s", (r.sku,)).fetchone()["product_id"]
                price = Decimal(str(r.unit_price))
                c.execute("insert into po_lines(po_id,line_no,product_id,qty,unit_price) values (%s,%s,%s,%s,%s)",
                          (po_id, k, pid, r.suggested_qty, price))
                amount += price * r.suggested_qty
            fx = c.execute("select rate_to_usd from fx_rates where currency=%s", (s["currency"],)).fetchone()
            usd = (amount * fx["rate_to_usd"]).quantize(Decimal("0.01"))
            role = required_role(usd, site)
            audit(c, created_by, "draft_po", "purchase_order", po_number,
                  {"amount": str(amount), "currency": s["currency"], "amount_usd": str(usd), "required_role": role})
            created.append(dict(po_number=po_number, supplier=sup_code, lines=len(g), amount=float(amount),
                                currency=s["currency"], amount_usd=float(usd), required_approver=role,
                                status="draft"))
    return created


def decide(po_number: str, approver: str, approve: bool, note: str = "") -> dict:
    """approver is a role identity such as 'site_manager.bog', 'head_of_procurement' or 'cfo'."""
    if approver == "agent" or approver.startswith("agent"):
        raise ApprovalError("AI agents cannot approve purchase orders (policy section 8).")
    with connection() as c:
        po = c.execute("""select po.*, s.code site from purchase_orders po join sites s using (site_id)
                          where po_number=%s for update""", (po_number,)).fetchone()
        if po is None:
            raise ValueError(f"PO {po_number} not found")
        if po["status"] != "draft":
            raise ApprovalError(f"PO {po_number} is {po['status']}, only drafts can be decided")
        if po["created_by"] == approver:
            raise ApprovalError("Segregation of duties: the creator of a PO cannot approve it.")
        amt = c.execute("""select sum(qty*unit_price) a from po_lines where po_id=%s""", (po["po_id"],)).fetchone()["a"]
        fx = c.execute("select rate_to_usd from fx_rates where currency=%s", (po["currency"],)).fetchone()
        usd = (amt * fx["rate_to_usd"]).quantize(Decimal("0.01"))
        role = required_role(usd, po["site"])
        rank = {"site_manager": 1, "head_of_procurement": 2, "cfo": 3}
        if approve and rank[approver.split(".")[0]] < rank[role.split(".")[0]]:
            raise ApprovalError(f"PO amount {workspace.money()} {usd} requires {role}; {approver} is not enough.")
        if approve and approver.startswith("site_manager.") and approver != f"site_manager.{po['site'].lower()}":
            raise ApprovalError("A site manager can only approve purchase orders of their own site.")
        status = "approved" if approve else "rejected"
        c.execute("update purchase_orders set status=%s, approved_by=%s, approved_at=now() where po_id=%s",
                  (status, approver if approve else None, po["po_id"]))
        audit(c, approver, status, "purchase_order", po_number, {"amount_usd": str(usd), "note": note})
    return dict(po_number=po_number, status=status, amount_usd=float(usd), decided_by=approver)

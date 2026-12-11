"""Three-way match: purchase order (what we asked for) vs goods receipt (what arrived) vs invoice (what we are
charged). Pure, deterministic rules: the same input always gives the same exceptions, and each one carries the
expected value, the actual value and the money at risk."""
from __future__ import annotations

from decimal import Decimal

from p2p.db.conn import audit, connection
from p2p.ingest.models import D2

TOL = Decimal("0.01")


def _exc(out: list, type_: str, severity: str, message: str, line_id=None, expected=None, actual=None,
         impact: Decimal | None = None):
    out.append(dict(type=type_, severity=severity, message=message, invoice_line_id=line_id,
                    expected=None if expected is None else str(expected),
                    actual=None if actual is None else str(actual),
                    amount_impact=None if impact is None else impact.quantize(D2)))


def evaluate(conn, invoice_id: int) -> list[dict]:
    inv = conn.execute("select * from invoices where invoice_id=%s", (invoice_id,)).fetchone()
    lines = conn.execute("select * from invoice_lines where invoice_id=%s order by line_no", (invoice_id,)).fetchall()
    ex: list[dict] = []

    # --- duplicates: same supplier + same invoice number already registered earlier ---
    prev = conn.execute(
        """select invoice_id from invoices where supplier_tax_id=%s and invoice_number=%s and invoice_id<%s
           order by invoice_id limit 1""", (inv["supplier_tax_id"], inv["invoice_number"], invoice_id)).fetchone()
    if prev:
        _exc(ex, "duplicate_invoice", "high",
             f"Invoice {inv['invoice_number']} was already registered (invoice_id {prev['invoice_id']}). Do not pay.",
             expected="unique invoice number", actual=inv["invoice_number"], impact=inv["total"])
        return ex  # nothing else matters for a duplicate

    if inv["supplier_id"] is None:
        _exc(ex, "unknown_supplier", "high", f"Supplier tax id {inv['supplier_tax_id']} is not in the vendor master.")
        return ex

    # --- document arithmetic (supplier errors) ---
    tax_expected = Decimal(0)
    for ln in lines:
        calc = (ln["qty"] * ln["unit_price"]).quantize(D2)
        if abs(calc - ln["line_total"]) > TOL:
            _exc(ex, "arithmetic_error", "medium",
                 f"Line {ln['line_no']}: {ln['qty']} x {ln['unit_price']} = {calc}, invoice says {ln['line_total']}.",
                 ln["invoice_line_id"], calc, ln["line_total"], ln["line_total"] - calc)
        tax_expected += (ln["line_total"] * ln["tax_rate"] / 100).quantize(D2)
    s = sum((ln["line_total"] for ln in lines), Decimal(0))
    if abs(s - inv["subtotal"]) > TOL:
        _exc(ex, "arithmetic_error", "medium", f"Line totals add up to {s}, invoice subtotal is {inv['subtotal']}.",
             expected=s, actual=inv["subtotal"], impact=inv["subtotal"] - s)
    if abs(tax_expected - inv["tax_total"]) > max(TOL, Decimal("0.01") * len(lines)):
        _exc(ex, "tax_error", "medium",
             f"Tax by line rates should be {tax_expected}, invoice charges {inv['tax_total']}.",
             expected=tax_expected, actual=inv["tax_total"], impact=inv["tax_total"] - tax_expected)
    if abs(inv["subtotal"] + inv["tax_total"] - inv["total"]) > TOL:
        _exc(ex, "arithmetic_error", "medium", "Subtotal + tax does not equal the invoice total.",
             expected=inv["subtotal"] + inv["tax_total"], actual=inv["total"])

    # --- purchase order ---
    po = conn.execute("select * from purchase_orders where po_number=%s", (inv["po_number"],)).fetchone() \
        if inv["po_number"] else None
    if po is None:
        _exc(ex, "missing_po", "high", f"PO reference {inv['po_number']!r} does not exist. Policy: return invoice.")
        return ex
    if po["supplier_id"] != inv["supplier_id"]:
        _exc(ex, "po_supplier_mismatch", "high", f"PO {po['po_number']} belongs to another supplier.")
        return ex
    if po["currency"] != inv["currency"]:
        _exc(ex, "currency_mismatch", "high", f"PO is in {po['currency']}, invoice in {inv['currency']}.",
             expected=po["currency"], actual=inv["currency"])

    contract = conn.execute(
        """select contract_id, price_tolerance_pct from contracts where supplier_id=%s and %s between start_date
           and end_date""", (inv["supplier_id"], inv["issue_date"])).fetchone()
    tol_pct = contract["price_tolerance_pct"] if contract else Decimal(0)
    po_lines = {r["product_id"]: r for r in conn.execute(
        "select * from po_lines where po_id=%s", (po["po_id"],)).fetchall()}
    received = {r["product_id"]: r["qty"] for r in conn.execute(
        """select pl.product_id, coalesce(sum(gl.qty_received),0) qty from po_lines pl
           left join gr_lines gl on gl.po_line_id=pl.po_line_id where pl.po_id=%s group by pl.product_id""",
        (po["po_id"],)).fetchall()}
    has_receipt = conn.execute("select 1 from goods_receipts where po_id=%s", (po["po_id"],)).fetchone()
    if not has_receipt:
        _exc(ex, "no_goods_receipt", "medium", f"No goods receipt for PO {po['po_number']} yet: hold payment.")
    # quantities already billed for this PO by earlier, non-duplicate invoices
    billed_before = {r["product_id"]: r["qty"] for r in conn.execute(
        """select il.product_id, sum(il.qty) qty from invoice_lines il join invoices i using (invoice_id)
           where i.po_number=%s and i.invoice_id<%s and i.status <> 'needs_review'
             and not exists (select 1 from match_exceptions e where e.invoice_id=i.invoice_id
                             and e.type='duplicate_invoice')
           group by il.product_id""", (po["po_number"], invoice_id)).fetchall()}

    for ln in lines:
        pid = ln["product_id"]
        if pid is None or pid not in po_lines:
            _exc(ex, "unknown_item", "high",
                 f"Line {ln['line_no']}: item {ln['item_code']} ({ln['description']}) is not on PO {po['po_number']}.",
                 ln["invoice_line_id"], "item on PO", ln["item_code"], ln["line_total"])
            continue
        agreed = None
        if contract:
            cp = conn.execute("select agreed_price from contract_prices where contract_id=%s and product_id=%s",
                              (contract["contract_id"], pid)).fetchone()
            agreed = cp["agreed_price"] if cp else None
        ref_price = agreed if agreed is not None else po_lines[pid]["unit_price"]
        limit = (ref_price * (1 + tol_pct / 100)).quantize(Decimal("0.0001"))
        if ln["unit_price"] > limit + Decimal("0.00001"):
            _exc(ex, "price_over_contract", "high",
                 f"Line {ln['line_no']} ({ln['item_code']}): unit price {ln['unit_price']} vs agreed {ref_price} "
                 f"(tolerance {tol_pct}%).", ln["invoice_line_id"], ref_price, ln["unit_price"],
                 (ln["unit_price"] - ref_price) * ln["qty"])
        if has_receipt:
            available = received.get(pid, Decimal(0)) - billed_before.get(pid, Decimal(0))
            if ln["qty"] > available:
                _exc(ex, "qty_over_received", "high",
                     f"Line {ln['line_no']} ({ln['item_code']}): billed {ln['qty']} units but only {available} "
                     "received and not yet billed.", ln["invoice_line_id"], available, ln["qty"],
                     (ln["qty"] - available) * ln["unit_price"])
    return ex


def match_invoice(invoice_id: int, actor: str = "matcher") -> dict:
    with connection() as conn:
        conn.execute("delete from match_exceptions where invoice_id=%s", (invoice_id,))
        ex = evaluate(conn, invoice_id)
        for e in ex:
            conn.execute(
                """insert into match_exceptions(invoice_id, invoice_line_id, type, severity, expected, actual,
                   amount_impact, message) values (%s,%s,%s,%s,%s,%s,%s,%s)""",
                (invoice_id, e["invoice_line_id"], e["type"], e["severity"], e["expected"], e["actual"],
                 e["amount_impact"], e["message"]))
        status = "exception" if any(e["severity"] in ("high", "medium") for e in ex) else "matched"
        conn.execute("update invoices set status=%s where invoice_id=%s", (status, invoice_id))
        audit(conn, actor, "three_way_match", "invoice", str(invoice_id),
              {"status": status, "exceptions": [e["type"] for e in ex]})
    return {"status": status, "exceptions": [{k: (str(v) if v is not None else None) for k, v in e.items()}
                                             for e in ex]}

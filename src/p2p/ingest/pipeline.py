"""Invoice ingestion: file -> canonical invoice -> database -> three-way match. Every step is audited."""
from __future__ import annotations

import hashlib
import re
from pathlib import Path

from p2p.analytics.match import match_invoice
from p2p.config import settings
from p2p.db.conn import audit, connection
from p2p.ingest.models import InvoiceData
from p2p.ingest.pdf import extract_pdf
from p2p.ingest.ubl import UBLError, parse_ubl

MAX_BYTES = 10 * 1024 * 1024


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def same_tax_id(a: str, b: str) -> bool:
    """901.234.567-7, 901234567-7 and 901234567 are the same company: dots do not count, and the Colombian check digit
    only counts when both carry it."""
    def split(t: str) -> tuple[str, str]:
        m = re.fullmatch(r"(\d{6,})-?(\d)" if "-" in t else r"(.+)()", re.sub(r"[^A-Z0-9-]", "", t.upper()))
        return (m[1], m[2]) if m else (re.sub(r"[^A-Z0-9]", "", t.upper()), "")
    (x, dx), (y, dy) = split(a), split(b)
    return bool(x) and x == y and (not dx or not dy or dx == dy)


def store_invoice(conn, inv: InvoiceData, *, source_format: str, source_file: str, file_hash: str,
                  extraction: str, status: str = "ingested") -> int:
    sup = next((s for s in conn.execute("select supplier_id, tax_id from suppliers order by supplier_id").fetchall()
                if same_tax_id(s["tax_id"], inv.supplier_tax_id)), None)
    row = conn.execute(
        """insert into invoices(invoice_number, supplier_id, supplier_tax_id, po_number, issue_date, due_date,
           currency, subtotal, tax_total, total, source_format, source_file, file_sha256, extraction, status)
           values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) returning invoice_id""",
        (inv.invoice_number, sup["supplier_id"] if sup else None, inv.supplier_tax_id, inv.po_number,
         inv.issue_date, inv.due_date, inv.currency, inv.subtotal, inv.tax_total, inv.total, source_format,
         source_file, file_hash, extraction, status)).fetchone()
    iid = row["invoice_id"]
    for ln in inv.lines:
        pid = conn.execute("select product_id from products where upper(sku)=upper(%s)", (ln.item_code,)).fetchone()
        if pid is None:     # the supplier uses its own codes: the same name, if only one product has it
            same = conn.execute("select product_id from products where lower(description)=lower(%s)", (ln.description,)).fetchall()
            pid = same[0] if len(same) == 1 else None
        conn.execute(
            """insert into invoice_lines(invoice_id, line_no, product_id, item_code, description, qty, unit_price,
               line_total, tax_rate) values (%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
            (iid, ln.line_no, pid["product_id"] if pid else None, ln.item_code, ln.description, ln.qty,
             ln.unit_price, ln.line_total, ln.tax_rate))
    return iid


def ingest_file(path: Path, actor: str = "system", model: str | None = None) -> dict:
    """Idempotent: the same file (by SHA-256) is never stored twice."""
    path = Path(path)
    data = path.read_bytes()
    if len(data) > MAX_BYTES:
        return dict(file=path.name, result="rejected", reason="file larger than 10 MB")
    h = sha256(data)
    try:
        rel = path.resolve().relative_to(settings.root).as_posix()
    except ValueError:
        rel = path.name
    with connection() as conn:
        dup = conn.execute("select invoice_id, invoice_number from invoices where file_sha256=%s", (h,)).fetchone()
        if dup:
            return dict(file=path.name, result="already_ingested", invoice_id=dup["invoice_id"])

    suffix = path.suffix.lower()
    extra: dict = {}
    if suffix == ".xml":
        try:
            inv, fmt, warnings = parse_ubl(data)
        except UBLError as e:
            return dict(file=path.name, result="rejected", reason=str(e))
        extraction, status, extra = "deterministic", "ingested", {"warnings": warnings}
    elif suffix == ".pdf":
        r = extract_pdf(path, model=model)
        fmt, inv = "pdf", r["invoice"]
        extraction = "llm"
        status = "ingested" if r["status"] == "ok" else "needs_review"
        extra = {"issues": r["issues"], "attempts": r["attempts"], "llm_seconds": r["llm_seconds"]}
        if inv is None:
            with connection() as conn:
                audit(conn, actor, "ingest_failed", "file", path.name, extra)
            return dict(file=path.name, result="needs_review", **extra)
    else:
        return dict(file=path.name, result="rejected", reason=f"unsupported file type {suffix}")

    with connection() as conn:
        iid = store_invoice(conn, inv, source_format=fmt, source_file=rel, file_hash=h, extraction=extraction,
                            status=status)
        audit(conn, actor, "ingest", "invoice", str(iid), {"file": path.name, "format": fmt, **extra})
    match = match_invoice(iid) if status == "ingested" else {"status": "needs_review", "exceptions": []}
    return dict(file=path.name, result=match["status"], invoice_id=iid, invoice_number=inv.invoice_number,
                format=fmt, extraction=extraction, exceptions=match["exceptions"], **extra)

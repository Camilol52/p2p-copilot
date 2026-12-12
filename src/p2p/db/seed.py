"""Loads the generated dataset into the database (master data, ERP history, sales, inventory, invoices)."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

import pandas as pd

from p2p.analytics.match import match_invoice
from p2p.config import settings
from p2p.db.conn import audit, connection, drop_database, ensure_database
from p2p.ingest.models import InvoiceData
from p2p.ingest.pipeline import ingest_file, sha256, store_invoice
from p2p.synth.master import APPROVAL_POLICY


def approver_for(amount_usd: Decimal, site: str) -> str:
    if amount_usd <= APPROVAL_POLICY["site_manager_max_usd"]:
        return f"site_manager.{site.lower()}"
    if amount_usd <= APPROVAL_POLICY["procurement_head_max_usd"]:
        return "head_of_procurement"
    return "cfo"


def seed(reset: bool = True, verbose: bool = True) -> dict:
    gen = settings.generated_dir
    master = json.loads((gen / "master.json").read_text(encoding="utf-8"))
    erp = json.loads((gen / "erp.json").read_text(encoding="utf-8"))
    if reset:
        drop_database()
    ensure_database()
    fx = {k: Decimal(v) for k, v in master["fx_to_usd"].items()}
    with connection() as c:
        for cur, rate in fx.items():
            c.execute("insert into fx_rates values (%s,%s,%s)", (cur, rate, master["today"]))
        site_id = {}
        for s in master["sites"]:
            site_id[s["code"]] = c.execute(
                "insert into sites(code,name,city,country,currency) values (%s,%s,%s,%s,%s) returning site_id",
                (s["code"], s["name"], s["city"], s["country"], s["currency"])).fetchone()["site_id"]
        sup_id = {}
        for s in master["suppliers"]:
            sup_id[s["code"]] = c.execute(
                """insert into suppliers(code,name,tax_id,country,currency,invoice_channel,lead_time_days)
                   values (%s,%s,%s,%s,%s,%s,%s) returning supplier_id""",
                (s["code"], s["name"], s["tax_id"], s["country"], s["currency"], s["channel"],
                 s["lead_time"])).fetchone()["supplier_id"]
        prod_id = {}
        for p in master["products"]:
            prod_id[p["sku"]] = c.execute(
                """insert into products(sku,description,category,list_price_usd,pack_size,supplier_id)
                   values (%s,%s,%s,%s,%s,%s) returning product_id""",
                (p["sku"], p["description"], p["category"], p["list_price_usd"], p["pack"], sup_id[p["supplier"]])
            ).fetchone()["product_id"]
        for s in master["suppliers"]:
            doc = next(d for d in master["documents"] if d["supplier_code"] == s["code"])
            cid = c.execute(
                """insert into contracts(code,supplier_id,start_date,end_date,currency,payment_terms_days,
                   price_tolerance_pct,language,file_path) values (%s,%s,'2026-01-01','2027-12-31',%s,%s,%s,%s,%s)
                   returning contract_id""",
                (f"CT-{s['code']}", sup_id[s["code"]], s["currency"], s["payment_terms"], s["tolerance_pct"],
                 s["language"], Path(doc["file"]).relative_to(settings.root).as_posix())).fetchone()["contract_id"]
            for p in master["products"]:
                if p["supplier"] == s["code"]:
                    c.execute("insert into contract_prices values (%s,%s,%s)", (cid, prod_id[p["sku"]], p["cost"]))

        for po in erp["purchase_orders"]:
            amount = sum(Decimal(str(line["qty"])) * Decimal(str(line["unit_price"])) for line in po["lines"])
            approver = approver_for(amount * fx[po["currency"]], po["site"])
            ts = datetime.fromisoformat(po["order_date"]).replace(tzinfo=timezone.utc)
            po_id = c.execute(
                """insert into purchase_orders(po_number,supplier_id,site_id,order_date,currency,status,created_by,
                   approved_by,approved_at) values (%s,%s,%s,%s,%s,%s,%s,%s,%s) returning po_id""",
                (po["po_number"], sup_id[po["supplier"]], site_id[po["site"]], po["order_date"], po["currency"],
                 "received" if po["receipt"] else "approved", f"buyer.{po['site'].lower()}", approver, ts)
            ).fetchone()["po_id"]
            line_ids = {}
            for line in po["lines"]:
                line_ids[line["line_no"]] = c.execute(
                    "insert into po_lines(po_id,line_no,product_id,qty,unit_price) values (%s,%s,%s,%s,%s) "
                    "returning po_line_id", (po_id, line["line_no"], prod_id[line["sku"]], line["qty"], line["unit_price"])
                ).fetchone()["po_line_id"]
            if po["receipt"]:
                r = po["receipt"]
                gr = c.execute("insert into goods_receipts(gr_number,po_id,received_date) values (%s,%s,%s) "
                               "returning gr_id", (r["gr_number"], po_id, r["received_date"])).fetchone()["gr_id"]
                for rl in r["lines"]:
                    c.execute("insert into gr_lines(gr_id,po_line_id,qty_received) values (%s,%s,%s)",
                              (gr, line_ids[rl["line_no"]], rl["qty_received"]))

        sales = pd.read_parquet(gen / "sales.parquet")
        with c.cursor().copy("copy sales(sale_date,site_id,product_id,qty,revenue) from stdin") as cp:
            for r in sales.itertuples(index=False):
                cp.write_row((r.sale_date, site_id[r.site], prod_id[r.StockCode], r.qty, r.revenue))
        for r in erp["inventory"]:
            c.execute("insert into inventory values (%s,%s,%s,%s)",
                      (site_id[r["site"]], prod_id[r["sku"]], r["on_hand"], r["as_of"]))
        audit(c, "system", "seed", "database", None, {"purchase_orders": len(erp["purchase_orders"])})

    # Historical invoices (archive). XML goes through the real deterministic parser; PDFs of the past are
    # loaded from the previous system's records (LLM extraction is exercised on the inbox and in evals).
    truth = [json.loads(line) for line in (settings.root / "evals/datasets/invoices_truth.jsonl").read_text(encoding="utf-8").splitlines()]
    archive = sorted((t for t in truth if t["split"] == "archive"), key=lambda t: (t["issue_date"], t["file"]))
    counts = {"xml": 0, "pdf_history": 0}
    for t in archive:
        f = settings.root / t["file"]
        if f.suffix == ".xml":
            ingest_file(f, actor="seed")
            counts["xml"] += 1
        else:
            inv = InvoiceData(invoice_number=t["number"], supplier_tax_id=t["supplier_tax_id"],
                              po_number=t["po_number"], issue_date=t["issue_date"], due_date=t["due_date"],
                              currency=t["currency"], subtotal=t["subtotal"], tax_total=t["tax_total"],
                              total=t["total"], lines=t["lines"])
            with connection() as c:
                iid = store_invoice(c, inv, source_format="pdf", source_file=t["file"],
                                    file_hash=sha256(f.read_bytes()), extraction="historical")
            match_invoice(iid, actor="seed")
            counts["pdf_history"] += 1
    if verbose:
        print(f"seeded: {len(erp['purchase_orders'])} POs, {len(sales)} sales rows, invoices {counts}")
    return counts


if __name__ == "__main__":
    seed()

"""Stores a person's own company in its own database and makes it the active one; also removes it completely."""
from __future__ import annotations

import re
from collections import defaultdict
from datetime import timedelta
from decimal import Decimal

from p2p import workspace
from p2p.analytics import forecast
from p2p.company_read import LEAD_DAYS, ImportProblem, read, text
from p2p.config import settings
from p2p.db.conn import audit, connection, drop_database, ensure_database, read_df
from p2p.workspace import plain

CURRENCIES = ("COP", "USD", "MXN", "EUR")


def _codes(sites: dict[str, str]) -> dict[str, str]:
    """Short, unique codes from the names people use: «Chapinero Alto» -> CHAPINEROA."""
    out: dict[str, str] = {}
    for k, name in sites.items():
        base = re.sub(r"[^A-Z0-9]", "", plain(name).upper())[:10] or "SEDE"
        code, n = base, 2
        while code in out.values():
            code, n = f"{base[:8]}{n}", n + 1
        out[k] = code
    return out


def _store(c, d: dict, currency: str, rates: dict, codes: dict[str, str], actor: str) -> dict:
    last = max(k[0] for k in d["sales"])
    first = min([k[0] for k in d["sales"]] + [o["date"] for o in d["orders"].values()])
    c.execute("alter table contracts alter column payment_terms_days drop not null")    # unknown terms stay unknown
    for cur, rate in rates.items():
        c.execute("insert into fx_rates values (%s,%s,%s)", (cur, rate, last))
    site_id = {k: c.execute("insert into sites(code,name,city,country,currency) values (%s,%s,%s,'CO',%s) returning site_id",
                            (codes[k], n, n, currency)).fetchone()["site_id"] for k, n in d["sites"].items()}
    sup_id, contract = {}, {}
    for i, (k, s) in enumerate(d["suppliers"].items(), 1):
        code = f"SUP-CO-{i:02d}"
        sup_id[k] = c.execute(
            """insert into suppliers(code,name,tax_id,country,currency,invoice_channel,lead_time_days)
               values (%s,%s,%s,'CO',%s,'pdf',%s) returning supplier_id""",
            (code, s["name"], s.get("tax_id") or f"sin-nit-{i}", currency, s.get("lead", LEAD_DAYS))).fetchone()["supplier_id"]
        contract[k] = c.execute(
            """insert into contracts(code,supplier_id,start_date,end_date,currency,payment_terms_days,price_tolerance_pct,
               language,file_path) values (%s,%s,%s,'2099-12-31',%s,%s,0,'es','') returning contract_id""",
            (f"CT-{code}", sup_id[k], first - timedelta(days=366), currency, s.get("terms"))).fetchone()["contract_id"]
    sold = defaultdict(lambda: [0.0, 0.0])
    for (_, _, p), (q, v) in d["sales"].items():
        sold[p][0] += v
        sold[p][1] += q
    prod_id = {}
    for k, p in d["products"].items():
        v, q = sold[k]
        unit = Decimal(str(round(v / q, 4) if q > 0 and v > 0 else 0)) * rates[currency]
        prod_id[k] = c.execute(
            "insert into products(sku,description,category,list_price_usd,supplier_id) values (%s,%s,%s,%s,%s) returning product_id",
            (p["sku"], p["name"], p["category"], unit, sup_id[p["supplier"]])).fetchone()["product_id"]
        c.execute("insert into contract_prices values (%s,%s,%s)", (contract[p["supplier"]], prod_id[k], p["cost"]))
    with c.cursor().copy("copy sales(sale_date,site_id,product_id,qty,revenue) from stdin") as cp:
        for (day, s, p), (q, v) in d["sales"].items():
            cp.write_row((day, site_id[s], prod_id[p], round(q, 3), round(v, 2)))
    for (s, p), q in d["stock"].items():
        c.execute("insert into inventory values (%s,%s,%s,%s)", (site_id[s], prod_id[p], q, last))
    for n, (po, o) in enumerate(d["orders"].items(), 1):
        done = all(ln["received"] >= ln["qty"] for ln in o["lines"].values())
        po_id = c.execute(
            """insert into purchase_orders(po_number,supplier_id,site_id,order_date,currency,status,created_by)
               values (%s,%s,%s,%s,%s,%s,'import') returning po_id""",
            (po, sup_id[o["supplier"]], site_id[o["site"]], o["date"], currency, "received" if done else "approved")).fetchone()["po_id"]
        gr = c.execute("insert into goods_receipts(gr_number,po_id,received_date) values (%s,%s,%s) returning gr_id",
                       (f"GR-{n:05d}", po_id, o["received_on"])).fetchone()["gr_id"] if o["received_on"] else None
        for i, (p, ln) in enumerate(o["lines"].items(), 1):
            line = c.execute("insert into po_lines(po_id,line_no,product_id,qty,unit_price) values (%s,%s,%s,%s,%s) returning po_line_id",
                             (po_id, i, prod_id[p], ln["qty"], ln["price"])).fetchone()["po_line_id"]
            if gr:
                c.execute("insert into gr_lines(gr_id,po_line_id,qty_received) values (%s,%s,%s)", (gr, line, ln["received"]))
    counts = {"sales_rows": len(d["sales"]), "products": len(d["products"]), "sites": len(d["sites"]),
              "suppliers": len([k for k in d["suppliers"] if k]), "orders": len(d["orders"]), "stock": len(d["stock"])}
    audit(c, actor, "company_import", "database", None, counts)
    return counts


def load(data: bytes, filename: str, company: str, currency: str, per_usd: float, actor: str) -> dict:
    """Replaces the person's company with the contents of the file. The file is checked completely before anything is lost."""
    if currency not in CURRENCIES or not 0 < per_usd < 1e6:
        raise ImportProblem([("Choose the currency and how much one dollar is worth.", "Elige la moneda y cuánto vale un dólar.")])
    d = read(data, filename)
    with workspace.using("demo"):
        rates = dict(read_df("select currency, rate_to_usd from fx_rates").itertuples(index=False, name=None))
    rates["USD"] = Decimal(1)
    per_usd = 1 if currency == "USD" else per_usd
    rates[currency] = Decimal(1) / Decimal(str(per_usd))
    rates = {k: round(Decimal(str(v)) / rates[currency], 8) for k, v in rates.items()}     # everything relative to the company's currency
    codes = _codes(d["sites"])
    remove()
    try:
        with workspace.using("own"):
            ensure_database()
            with connection() as c:
                counts = _store(c, d, currency, rates, codes, actor)
            forecast.run(verbose=False, limit=120)
    except Exception:
        remove()        # never leave half a company behind
        raise
    days = [k[0] for k in d["sales"]]
    profile = {"company": text(company, 40) or "Mi empresa", "currency": currency, "per_usd": per_usd, "today": max(days).isoformat(), "first": min(days).isoformat(),
               "sites": [{"code": codes[k], "en": n, "es": n} for k, n in d["sites"].items()]}
    workspace.set_own(profile)
    workspace.activate("own")
    return {**profile, "counts": counts, "notes": [{"en": a, "es": b} for a, b in d["notes"]]}


def remove() -> None:
    """Deletes the person's company completely: database, uploaded invoices and contracts."""
    workspace.set_own(None)
    with workspace.using("own"):
        drop_database()
    uploads = settings.data_dir / "uploads"
    for pattern in ("own_*", "contracts/own_*"):
        for f in uploads.glob(pattern):
            f.unlink(missing_ok=True)

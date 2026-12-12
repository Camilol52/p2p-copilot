"""Generates the whole demo dataset, reproducibly (seed 42).

Real part: daily sales of the 120 most regular products of the public UCI "Online Retail II" dataset
(CC BY 4.0), shifted +15 years so history ends on 2026-12-09.
Synthetic part: suppliers, contracts, purchase orders, goods receipts and supplier invoices (UBL 2.1 XML for
DIAN and Peppol profiles, PDF for the rest) with injected, LABELLED supplier errors used as ground truth.

Run: python -m p2p.synth.generate
"""
from __future__ import annotations

import json
import math
import random
import shutil
from dataclasses import asdict
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

import numpy as np
import pandas as pd

from p2p.config import settings
from p2p.synth import contracts as contract_docs
from p2p.synth.master import (DATE_SHIFT_YEARS, DOMESTIC_TAX, FX_TO_USD, SITES, SUPPLIERS, TODAY, classify)
from p2p.synth.pdf_writer import write_invoice_pdf
from p2p.synth.ubl_writer import write_ubl

N_PRODUCTS = 120
GBP_TO_USD = Decimal("1.27")
ORDER_START = date(2026, 6, 8)
ORDER_EVERY_DAYS = 14
INBOX_FROM = date(2026, 11, 26)      # invoices issued from this date are "new" (to be ingested in the demo)
BUYER = {"name": "Andina Home Retail S.A.S.", "tax_id": "901999888-1", "country": "CO",
         "address": "Av. Calle 100 # 19-61, Bogotá, Colombia"}
BUYER_MX = {"name": "Andina Home Retail México S.A. de C.V.", "tax_id": "AHR210101MX5", "country": "MX",
            "address": "Av. Insurgentes Sur 1602, Ciudad de México, México"}
LATE_PROB = {"SUP-CO-01": 0.06, "SUP-CO-02": 0.12, "SUP-CO-03": 0.04, "SUP-MX-01": 0.18,
             "SUP-US-01": 0.25, "SUP-US-02": 0.10, "SUP-ES-01": 0.30, "SUP-ES-02": 0.15}
ANOMALY_RATES = [  # (type, probability per invoice)
    ("price_over_contract", 0.045), ("qty_over_received", 0.04), ("duplicate_invoice", 0.02),
    ("arithmetic_error", 0.015), ("tax_error", 0.015), ("unknown_item", 0.012),
]

D2 = Decimal("0.01")


def q2(x: Decimal) -> Decimal:
    return x.quantize(D2, rounding=ROUND_HALF_UP)


def load_sales(raw: Path) -> tuple[pd.DataFrame, pd.DataFrame]:
    pq = raw / "online_retail_ii.parquet"
    if not pq.exists():
        xs = pd.read_excel(raw / "online_retail_II.xlsx", sheet_name=None,
                           dtype={"Invoice": str, "StockCode": str})
        df = pd.concat(xs.values(), ignore_index=True)
        for c in ("Description", "Country", "StockCode", "Invoice"):
            df[c] = df[c].astype("string")
        df.to_parquet(pq)
    df = pd.read_parquet(pq)
    ok = df[(df.Quantity > 0) & (df.Price > 0) & ~df.Invoice.str.startswith("C")
            & df.StockCode.str.match(r"^\d{5}[A-Z]?$")].copy()
    ok["day"] = ok.InvoiceDate.dt.normalize()
    stats = ok.groupby("StockCode").agg(days=("day", "nunique"), desc=("Description", "first"),
                                        price=("Price", "median"))
    top = stats.sort_values(["days", "price"], ascending=False).head(N_PRODUCTS)
    ok = ok[ok.StockCode.isin(top.index)]
    cid = ok["Customer ID"].fillna(0).astype(int) % 10
    ok["site"] = np.select([cid <= 4, cid <= 7], ["BOG", "MDE"], "MEX")
    ok["sale_date"] = (ok.day + pd.DateOffset(years=DATE_SHIFT_YEARS)).dt.date
    ok["rev_gbp"] = ok.Quantity * ok.Price
    sales = ok.groupby(["sale_date", "site", "StockCode"], as_index=False).agg(qty=("Quantity", "sum"),
                                                                               rev_gbp=("rev_gbp", "sum"))
    return top, sales


def main() -> None:
    rng = random.Random(42)
    out = settings.generated_dir
    if out.exists():
        shutil.rmtree(out)
    (out / "invoices" / "archive").mkdir(parents=True)
    (out / "invoices" / "inbox").mkdir(parents=True)
    today = date.fromisoformat(TODAY)

    top, sales = load_sales(settings.raw_dir / "uci")
    sup_by_code = {s.code: s for s in SUPPLIERS}

    # ---------- products and contract prices ----------
    products = []
    for code, r in top.iterrows():
        desc = " ".join(str(r.desc).split()).title()
        cat, sup = classify(desc)
        list_usd = q2(Decimal(str(r.price)) * GBP_TO_USD)
        s = sup_by_code[sup]
        ratio = Decimal(str(round(rng.uniform(0.42, 0.58), 3)))
        price = list_usd * ratio / FX_TO_USD[s.currency]
        price = price.quantize(Decimal("1"), ROUND_HALF_UP) if s.currency == "COP" else q2(price)
        pack = 24 if list_usd < 1.5 else 12 if list_usd < 4 else 6
        products.append(dict(sku=code, description=desc, category=cat, supplier=sup, list_price_usd=list_usd,
                             cost=price, pack=pack))
    prod = {p["sku"]: p for p in products}

    # ---------- revenue in site currency ----------
    site_cur = {s[0]: s[4] for s in SITES}
    sales["revenue"] = [
        float(q2(Decimal(str(g)) * GBP_TO_USD / FX_TO_USD[site_cur[site]]))
        for g, site in zip(sales.rev_gbp, sales.site)
    ]
    sales = sales.drop(columns="rev_gbp")
    sales.to_parquet(out / "sales.parquet")
    sales["sale_date"] = pd.to_datetime(sales.sale_date)

    # ---------- purchase orders, receipts, invoices ----------
    pos, truth = [], []
    po_seq, inv_seq = 0, {s.code: 1000 for s in SUPPLIERS}
    d = ORDER_START
    while d <= today:
        for site, _, _, site_country, _ in SITES:
            window = sales[(sales.site == site) & (sales.sale_date >= pd.Timestamp(d - timedelta(days=28)))
                           & (sales.sale_date < pd.Timestamp(d))]
            demand = window.groupby("StockCode").qty.sum() / 28.0
            for s in SUPPLIERS:
                lines = []
                for sku, p in prod.items():
                    if p["supplier"] != s.code or demand.get(sku, 0) <= 0:
                        continue
                    need = demand[sku] * (ORDER_EVERY_DAYS + s.lead_time) * 1.1
                    qty = max(1, math.ceil(need / p["pack"])) * p["pack"]
                    lines.append(dict(line_no=len(lines) + 1, sku=sku, qty=qty, unit_price=p["cost"]))
                if not lines:
                    continue
                po_seq += 1
                po = dict(po_number=f"PO-2026-{po_seq:05d}", supplier=s.code, site=site, order_date=d.isoformat(),
                          currency=s.currency, lines=lines, receipt=None)
                late = rng.random() < LATE_PROB[s.code]
                delay = rng.randint(1, max(2, s.lead_time // 3)) if late else rng.randint(-2, 0)
                rdate = d + timedelta(days=s.lead_time + delay)
                if rdate <= today:
                    rec = []
                    for ln in lines:
                        got = ln["qty"]
                        if rng.random() < 0.06:
                            got = int(ln["qty"] * rng.uniform(0.7, 0.95))
                        rec.append(dict(line_no=ln["line_no"], qty_received=got))
                    po["receipt"] = dict(gr_number=f"GR-{po['po_number'][3:]}", received_date=rdate.isoformat(),
                                         lines=rec)
                pos.append(po)
                if not po["receipt"]:
                    continue
                idate = rdate + timedelta(days=rng.randint(0, 2))
                if idate > today:
                    continue
                inv_seq[s.code] += 1
                truth.extend(make_invoices(rng, s, po, idate, inv_seq[s.code], prod, site_country))
        d += timedelta(days=ORDER_EVERY_DAYS)

    # ---------- write invoice files ----------
    for t in truth:
        s = sup_by_code[t["supplier_code"]]
        folder = out / "invoices" / t["split"] / s.code
        folder.mkdir(parents=True, exist_ok=True)
        inv = invoice_doc(t, s)
        if s.channel == "pdf":
            path = folder / f"{t['file_stem']}.pdf"
            write_invoice_pdf(inv, path, s.language, layout=0 if s.country == "US" else 1)
        else:
            path = folder / f"{t['file_stem']}.xml"
            path.write_bytes(write_ubl(inv, "dian" if s.channel == "ubl_dian" else "peppol"))
        t["file"] = path.relative_to(settings.root).as_posix()

    # ---------- inventory snapshot ----------
    last = sales[sales.sale_date > pd.Timestamp(today - timedelta(days=28))]
    dd = last.groupby(["site", "StockCode"]).qty.sum() / 28.0
    inv_rows = []
    for (site, sku), v in dd.items():
        u = rng.random()
        days_cover = rng.choice([0, 1, 3]) if u < 0.12 else rng.uniform(100, 220) if u > 0.92 \
            else rng.uniform(5, 45)
        inv_rows.append(dict(site=site, sku=sku, on_hand=round(v * days_cover), as_of=TODAY))

    # ---------- contracts, policy and RAG questions ----------
    docs, rag_qa = contract_docs.write_all(out / "docs", products, rng)

    master = dict(
        today=TODAY, fx_to_usd={k: str(v) for k, v in FX_TO_USD.items()},
        sites=[dict(code=c, name=n, city=ci, country=co, currency=cu) for c, n, ci, co, cu in SITES],
        suppliers=[{**asdict(s), "tolerance_pct": str(s.tolerance_pct)} for s in SUPPLIERS],
        products=[{**p, "list_price_usd": str(p["list_price_usd"]), "cost": str(p["cost"])} for p in products],
        documents=docs,
    )
    (out / "master.json").write_text(json.dumps(master, ensure_ascii=False, indent=1), encoding="utf-8")
    (out / "erp.json").write_text(json.dumps(dict(purchase_orders=pos, inventory=inv_rows), default=str),
                                  encoding="utf-8")
    evals = settings.root / "evals" / "datasets"
    evals.mkdir(parents=True, exist_ok=True)
    with open(evals / "invoices_truth.jsonl", "w", encoding="utf-8") as f:
        for t in truth:
            f.write(json.dumps(t, default=str, ensure_ascii=False) + "\n")
    with open(evals / "rag_qa.jsonl", "w", encoding="utf-8") as f:
        for q in rag_qa:
            f.write(json.dumps(q, ensure_ascii=False) + "\n")

    n_anom = sum(1 for t in truth if t["anomalies"])
    print(f"products={len(products)} sales_rows={len(sales)} POs={len(pos)} invoices={len(truth)} "
          f"(inbox={sum(t['split'] == 'inbox' for t in truth)}, with anomalies={n_anom}) "
          f"docs={len(docs)} rag_questions={len(rag_qa)}")


def make_invoices(rng, s, po, idate: date, seq: int, prod: dict, site_country: str) -> list[dict]:
    tax_rate = DOMESTIC_TAX[s.country] if s.country == site_country else Decimal("0")
    received = {r["line_no"]: r["qty_received"] for r in po["receipt"]["lines"]}
    lines = []
    for ln in po["lines"]:
        q = received[ln["line_no"]]
        if q <= 0:
            continue
        lines.append(dict(sku=ln["sku"], qty=Decimal(q), unit_price=Decimal(str(ln["unit_price"]))))
    anomalies: list[dict] = []
    kind = None
    r = rng.random()
    if idate >= INBOX_FROM:  # the demo inbox gets ~4x the anomaly rate so a live run always shows exceptions
        r /= 4
    acc = 0.0
    for name, p in ANOMALY_RATES:
        acc += p
        if r < acc:
            kind = name
            break
    if kind == "price_over_contract":
        i = rng.randrange(len(lines))
        bump = s.tolerance_pct / 100 + Decimal(str(round(rng.uniform(0.015, 0.09), 3)))  # always beyond tolerance
        lines[i]["unit_price"] = q2(lines[i]["unit_price"] * (1 + bump))
        anomalies.append(dict(type=kind, line_no=i + 1))
    elif kind == "qty_over_received":
        i = rng.randrange(len(lines))
        po_qty = next(line["qty"] for line in po["lines"] if line["sku"] == lines[i]["sku"])
        pack = prod[lines[i]["sku"]]["pack"]
        lines[i]["qty"] = Decimal(max(po_qty, int(lines[i]["qty"]) + pack))
        anomalies.append(dict(type=kind, line_no=i + 1))
    elif kind == "unknown_item":
        others = [k for k, p in prod.items() if p["supplier"] == s.code and k not in {line["sku"] for line in lines}]
        if others:
            sku = rng.choice(others)
            lines.append(dict(sku=sku, qty=Decimal(prod[sku]["pack"]), unit_price=Decimal(str(prod[sku]["cost"]))))
            anomalies.append(dict(type=kind, line_no=len(lines)))
        else:
            kind = None

    out_lines = []
    for n, line in enumerate(lines, 1):
        total = q2(line["qty"] * line["unit_price"])
        out_lines.append(dict(line_no=n, item_code=line["sku"], description=prod[line["sku"]]["description"],
                              qty=line["qty"], unit_price=line["unit_price"], line_total=total, tax_rate=tax_rate,
                              tax_amount=q2(total * tax_rate / 100)))
    if kind == "arithmetic_error":
        i = rng.randrange(len(out_lines))
        out_lines[i]["line_total"] = q2(out_lines[i]["line_total"] * Decimal("1.1"))
        out_lines[i]["tax_amount"] = q2(out_lines[i]["line_total"] * tax_rate / 100)
        anomalies.append(dict(type=kind, line_no=i + 1))
    subtotal = sum((line["line_total"] for line in out_lines), Decimal(0))
    tax_total = sum((line["tax_amount"] for line in out_lines), Decimal(0))
    if kind == "tax_error":
        if tax_rate > 0:
            tax_total = q2(subtotal * (tax_rate + 3) / 100)
        else:
            tax_total = q2(subtotal * Decimal("0.05"))
        anomalies.append(dict(type=kind, line_no=None))
    prefix = {"SUP-CO-01": "FEV", "SUP-CO-02": "CLS", "SUP-CO-03": "PA", "SUP-MX-01": "A",
              "SUP-US-01": "BW-", "SUP-US-02": "LM", "SUP-ES-01": "HM26/", "SUP-ES-02": "TB-26-"}[s.code]
    number = f"{prefix}{seq}"
    base = dict(number=number, supplier_code=s.code, supplier_tax_id=s.tax_id, po_number=po["po_number"],
                site=po["site"], issue_date=idate.isoformat(),
                due_date=(idate + timedelta(days=s.payment_terms)).isoformat(), currency=s.currency,
                payment_terms=s.payment_terms, lines=out_lines, subtotal=subtotal, tax_total=tax_total,
                total=subtotal + tax_total, anomalies=anomalies, channel=s.channel,
                split="inbox" if idate >= INBOX_FROM else "archive",
                file_stem=f"{number.replace('/', '-')}_{po['po_number']}")
    result = [base]
    if kind is None and rng.random() < dict(ANOMALY_RATES)["duplicate_invoice"]:
        dup_date = idate + timedelta(days=rng.randint(4, 9))
        dup = {**base, "issue_date": dup_date.isoformat(),
               "due_date": (dup_date + timedelta(days=s.payment_terms)).isoformat(),
               "anomalies": [dict(type="duplicate_invoice", line_no=None)],
               "split": "inbox" if dup_date >= INBOX_FROM else "archive",
               "file_stem": base["file_stem"] + "_reenvio"}
        if dup_date <= date.fromisoformat(TODAY):
            result.append(dup)
    return result


def invoice_doc(t: dict, s) -> dict:
    buyer = BUYER_MX if t["site"] == "MEX" else BUYER
    return dict(number=t["number"], issue_date=t["issue_date"], due_date=t["due_date"], currency=t["currency"],
                po_number=t["po_number"], payment_terms=t["payment_terms"], lines=t["lines"],
                subtotal=t["subtotal"], tax_total=t["tax_total"], total=t["total"],
                supplier=dict(name=s.name, tax_id=s.tax_id, country=s.country, address=s.address, email=s.email),
                buyer=buyer)


if __name__ == "__main__":
    main()

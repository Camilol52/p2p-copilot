"""Someone loads their own company: the figures must match their file, errors must be explained, and the demo stays apart."""
import io
from datetime import date
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from openpyxl import Workbook, load_workbook

from p2p import company, workspace
from p2p.api.main import app
from p2p.company_read import ImportProblem, read, to_date, to_number
from p2p.company_template import template
from p2p.ingest.pipeline import same_tax_id
from p2p.synth.ubl_writer import write_ubl

c = TestClient(app)
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
HEAD = ["Fecha", "Producto", "Cantidad", "Venta total", "Costo unitario"]


def book(rows, head=HEAD, title="Ventas", **more) -> bytes:
    wb = Workbook()
    wb.active.title = title
    for r in [head, *rows]:
        wb.active.append(r)
    for name, data in more.items():
        ws = wb.create_sheet(name)
        for r in data:
            ws.append(r)
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def invoice(order_lines, number: str, extra: int = 0, price: float = 1) -> bytes:
    """The supplier's electronic invoice for one order, billing what arrived (plus ``extra``) at the agreed price."""
    lines = []
    for i, r in enumerate(order_lines, 1):
        qty, unit = Decimal(r[8] + extra), Decimal(str(round(r[7] * price, 2)))
        lines.append(dict(line_no=i, item_code=r[4], description=r[5], qty=qty, unit_price=unit, line_total=(qty * unit).quantize(Decimal("0.01")),
                          tax_rate=Decimal(19), tax_amount=(qty * unit * 19 / 100).quantize(Decimal("0.01"))))
    sub, tax = sum(x["line_total"] for x in lines), sum(x["tax_amount"] for x in lines)
    party = dict(name=order_lines[0][1], tax_id="900765432-6", country="CO", address="Calle 1")     # written without dots
    return write_ubl(dict(number=number, issue_date=order_lines[0][9].date().isoformat(), due_date=order_lines[0][9].date().isoformat(), currency="COP",
                          po_number=order_lines[0][0], payment_terms=45, lines=lines, subtotal=sub, tax_total=tax, total=sub + tax, supplier=party,
                          buyer={**party, "name": "Café Prueba"}), "dian")


def send(data: bytes, filename="ventas.xlsx", currency="COP", per_usd=4000, name="Café Prueba"):
    return c.post("/api/company/import", files={"file": (filename, data, XLSX)},
                  data={"name": name, "currency": currency, "per_usd": per_usd})


@pytest.fixture(scope="module", autouse=True)
def leave_nothing():
    yield
    company.remove()
    workspace.STATE.unlink(missing_ok=True)


@pytest.mark.parametrize("text,value", [
    ("25.000", 25000), ("1.234,50", 1234.5), ("$ 1,234.50", 1234.5), ("1.200.000", 1200000), ("0.125", 0.125), ("0,5", 0.5),
    ("12,5", 12.5), ("COP 8000", 8000), ("-3", -3), (7, 7), ("", None), ("doce", None), ("1.2.3", None), (float("nan"), None)])
def test_numbers_as_people_write_them(text, value):
    assert to_number(text) == value


@pytest.mark.parametrize("text,value", [("03/02/2026", date(2026, 2, 3)), ("2026-02-03", date(2026, 2, 3)),
                                        ("2026-02-03 10:00:00", date(2026, 2, 3)), ("31/02/2026", None), ("ayer", None)])
def test_dates_are_day_first(text, value):
    assert to_date(text) == value


@pytest.mark.parametrize("a,b,same", [
    ("901.234.567-7", "901234567-7", True), ("901234567", "901.234.567-7", True), ("901234567-1", "901234567-7", False),
    ("901234567-7", "901234568-7", False), ("84-3920175", "84-3920175", True), ("ESB12345678", "esb12345678", True), ("", "", False)])
def test_the_same_company_is_recognized_however_its_tax_id_is_written(a, b, same):
    assert same_tax_id(a, b) is same


def test_problems_are_explained_with_the_row_number():
    with pytest.raises(ImportProblem) as e:
        read(book([["03/02/2026", "Pan", 2, 9000, 2000], ["ayer", "Pan", "dos", 9000, 2000], ["03/02/2026", "Leche", 1, 5000, None]]), "v.xlsx")
    es = " ".join(p[1] for p in e.value.problems)
    assert "fila 3" in es and "ayer" in es and "dos" in es
    with pytest.raises(ImportProblem) as e:
        read(book([["03/02/2026", "Leche", 1, 5000, None]]), "v.xlsx")
    assert "costo" in e.value.problems[0][1]


@pytest.mark.parametrize("name,data", [("x.xlsx", b"not a workbook"), ("x.xlsx", book([["a", 1]], ["Color", "Forma"])), ("x.csv", b"")])
def test_unreadable_files_do_not_crash_nor_create_a_company(name, data):
    r = send(data, name)
    assert r.status_code == 422 and r.json()["problems"][0]["es"]
    assert c.get("/api/workspace").json()["active"] == "demo"


@pytest.mark.parametrize("lang", ["es", "en"])
def test_template_loads_as_it_is_and_matches_its_own_sums(lang):
    data = c.get(f"/api/company/template?lang={lang}").content
    rows = list(load_workbook(io.BytesIO(data), read_only=True).worksheets[0].iter_rows(min_row=2, values_only=True))
    sold, cost = sum(r[7] for r in rows), sum(r[6] * r[8] for r in rows)
    demo = c.get("/api/overview").json()

    r = send(data)
    assert r.status_code == 200, r.text
    ws = c.get("/api/workspace").json()
    assert ws["active"] == "own" and ws["company"] == "Café Prueba" and len(ws["sites"]) == 2

    days = [x[0].date() for x in rows]
    body = {"kind": "profit", "start": min(days).isoformat(), "end": max(days).isoformat(), "lang": lang}
    report = c.post("/api/reports", json=body).json()
    assert "USD" not in str(report) and "COP" in report["headline"]      # their own currency everywhere
    kpi = [k["value"] for k in report["kpis"]]
    assert kpi[0] == pytest.approx(sold, abs=0.05) and kpi[1] == pytest.approx(sold - cost, abs=0.05)

    # every screen and every report works on this company, also in the files
    site = ws["sites"][0]["code"]
    for path in ("overview", "spend/suppliers", "spend/monthly", "analytics/categories", "analytics/top-products", "analytics/slow-movers",
                 "analytics/suppliers", "analytics/price-variance", "exceptions", "exceptions/summary", "invoices", "inbox", "purchase-orders",
                 f"reorder/{site}", f"forecast/{site}/CAF-01", "documents", "audit", "reports/options", "public/summary", "users"):
        assert c.get(f"/api/{path}").status_code == 200, path
    assert c.get("/api/inbox").json() == []
    assert c.get("/api/public/summary").json()["contracts"] > 1000     # public data is shared
    for kind in ("executive", "profit", "spend", "invoices", "suppliers", "stock"):
        for fmt in ("pdf", "xlsx"):
            f = c.post("/api/reports/file", json={**body, "kind": kind, "site": site, "format": fmt})
            assert f.status_code == 200 and len(f.content) > 1500, (kind, fmt)

    # the copilot's tools see this company, not the demo
    from p2p.agent import tools
    assert tools.call("sales_and_profit", {"start_date": body["start"], "end_date": body["end"]})["TOTAL"]["revenue_cop"] == pytest.approx(sold, abs=0.05)
    assert site in str(tools.schemas()) and "MDE" not in str(tools.schemas())
    for tool in ("business_overview", "spend_by_supplier", "invoice_exceptions", "inventory_health", "supplier_performance", "contract_terms"):
        assert tools.call(tool, {"kind": "stockout_risk"} if tool == "inventory_health" else {})
    assert tools.call("run_sql", {"query": "select count(*) n from products"})["rows"] == [{"n": 9}]

    # an electronic invoice against an order of the workbook (OC-005 received 3 units less than ordered)
    orders = [r for r in load_workbook(io.BytesIO(data), read_only=True).worksheets[3].iter_rows(min_row=2, values_only=True) if r[0] == "OC-005"]
    clean, wrong = invoice(orders, "FV-1"), invoice(orders, "FV-2", extra=5, price=1.1)
    r = c.post("/api/invoices/upload", files={"file": ("a.xml", clean, "text/xml")}).json()
    assert (r["result"], r["exceptions"]) == ("matched", []), r
    r = c.post("/api/invoices/upload", files={"file": ("b.xml", wrong, "text/xml")}).json()
    assert {e["type"] for e in r["exceptions"]} == {"price_over_contract", "qty_over_received"}, r
    assert c.get("/api/overview").json()["money_at_risk_usd"] > 0

    drafts = c.post("/api/purchase-orders/draft", json={"site": site}).json()
    assert drafts and all(d["po_number"].startswith(f"PO-{max(days).year}-") for d in drafts)
    # limits are in dollars: a small order in pesos only needs the manager of the site
    assert min(drafts, key=lambda d: d["amount"])["required_approver"] == f"site_manager.{site.lower()}"
    boss = c.post(f"/api/purchase-orders/{drafts[0]['po_number']}/decision", json={"approve": True}, headers={"X-User": "cfo"})
    assert boss.status_code == 200
    assert c.post("/api/purchase-orders/draft", json={"site": "BOG"}).status_code == 400

    # back to the demo: untouched
    assert c.post("/api/workspace", json={"name": "demo"}).json()["company"] == "Andina Home Retail"
    assert c.get("/api/overview").json() == demo


def test_the_smallest_useful_file_works():
    csv = "Fecha;Producto;Cantidad;Venta total;Costo unitario\n03/02/2026;Pan;2;9.000;2.000\n04/02/2026;Pan;1;4.500;2.000\n"
    r = send(csv.encode("cp1252"), "ventas.csv", "USD", 1)
    assert r.status_code == 200, r.text
    k = c.post("/api/reports", json={"kind": "profit", "start": "2026-02-01", "end": "2026-02-28", "lang": "es"}).json()["kpis"]
    assert (k[0]["value"], k[1]["value"]) == (13500, 7500)
    for kind in ("executive", "spend", "invoices", "suppliers", "stock"):
        assert c.post("/api/reports", json={"kind": kind, "start": "2026-02-01", "end": "2026-02-28", "lang": "es"}).status_code == 200, kind
    for path in ("overview", "reorder/PRINCIPAL", "analytics/suppliers", "forecast/PRINCIPAL/P0001"):
        assert c.get(f"/api/{path}").status_code == 200, path


def test_a_bad_file_does_not_erase_what_was_loaded():
    assert c.get("/api/workspace").json()["own"]
    assert send(b"broken").status_code == 422
    assert c.get("/api/workspace").json()["own"]["company"] == "Café Prueba"


def test_text_that_looks_like_code_is_only_text():
    evil = "'); drop table sales; --"
    data = book([["03/02/2026", evil, 1, 100, 50], ["03/02/2026", "@SUM(1+1)*cmd", 1, 100, 50]])
    assert send(data, currency="USD", per_usd=1).status_code == 200
    f = c.post("/api/reports/file", json={"kind": "profit", "start": "2026-02-01", "end": "2026-02-28", "lang": "es", "format": "xlsx"})
    cells = [x for ws in load_workbook(io.BytesIO(f.content)).worksheets for row in ws.iter_rows() for x in row]
    assert any(x.value == evil for x in cells) and not any(x.data_type == "f" for x in cells)


def test_deleting_the_company_returns_to_the_demo():
    ws = c.post("/api/company/delete").json()
    assert ws["active"] == "demo" and ws["own"] is None
    assert c.post("/api/workspace", json={"name": "own"}).status_code == 404


def test_default_template_is_ready_for_both_languages():
    for lang in ("es", "en"):
        assert read(template(lang), "t.xlsx")["orders"]

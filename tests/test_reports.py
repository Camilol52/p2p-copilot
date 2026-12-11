"""Reports: the figures are right, the three outputs agree, and hostile names stay harmless."""
import io
from datetime import date

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from pypdf import PdfReader

from p2p.analytics.kpis import sales_by_category, spend_by_supplier
from p2p.api.main import app
from p2p.reports import KINDS, build
from p2p.reports.files import to_pdf, to_xlsx

c = TestClient(app)
A, B = date(2026, 1, 1), date(2026, 7, 31)


def test_profit_matches_an_independent_query():
    r = build("profit", A, B)
    cats = sales_by_category("2026-01-01", "2026-07-31")
    k = {x["label"]: x["value"] for x in r["kpis"]}
    assert k["Sales"] == pytest.approx(cats.revenue_usd.sum(), abs=1)
    assert k["Gross profit"] == pytest.approx(cats.revenue_usd.sum() - cats.cogs_usd.sum(), abs=1)
    # the months of the chart, the categories and the sites all add up to the same total
    assert sum(p["value"] for p in r["charts"][0]["data"]) == pytest.approx(k["Gross profit"], abs=1)
    assert sum(x[3] for x in r["tables"][0]["rows"]) == pytest.approx(k["Gross profit"], abs=1)
    assert sum(x[3] for x in r["tables"][1]["rows"]) == pytest.approx(k["Gross profit"], abs=1)
    assert len(r["charts"][0]["data"]) == 7


def test_purchases_match_the_dashboard():
    r = build("spend", A, date(2026, 12, 31))
    assert r["kpis"][0]["value"] == pytest.approx(spend_by_supplier().spend_usd.sum(), abs=1)


def test_filters_split_the_total():
    whole = build("profit", A, B)["kpis"][1]["value"]
    assert sum(build("profit", A, B, site=s)["kpis"][1]["value"] for s in ("BOG", "MDE", "MEX")) == pytest.approx(whole, abs=1)


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("lang", ["en", "es"])
def test_every_report_exports(kind, lang):
    r = build(kind, A, date(2026, 12, 9), lang)
    assert r["headline"] and r["kpis"] and not r["empty"]
    pdf = PdfReader(io.BytesIO(to_pdf(r, "Andina", "Ana")))
    text = " ".join(p.extract_text() for p in pdf.pages)
    assert r["title"] in text and r["kpis"][0]["text"] in text
    ws = load_workbook(io.BytesIO(to_xlsx(r, "Andina", "Ana"))).worksheets[0]
    assert [ws.cell(8 + i, 2).value for i in range(len(r["kpis"]))] == [pytest.approx(k["value"]) for k in r["kpis"]]


@pytest.mark.parametrize("kind", KINDS)
def test_period_without_data_is_said_and_still_exports(kind):
    r = build(kind, date(2020, 1, 1), date(2020, 1, 1), "es")
    assert r["empty"] == (kind != "stock")
    assert to_pdf(r) and to_xlsx(r)


def test_names_cannot_inject_markup_or_formulas():
    r = build("spend", A, date(2026, 12, 31))
    r["tables"][0]["rows"][0][0] = r["tables"][0]["text"][0][0] = '=HYPERLINK("http://x","<b>y")'
    assert to_pdf(r, "<b>A & B", "</para>")
    wb = load_workbook(io.BytesIO(to_xlsx(r, "=1+1", "=2")))
    assert all(cell.data_type != "f" for ws in wb for row in ws for cell in row)


def test_api():
    body = {"kind": "profit", "start": "2026-01-01", "end": "2026-07-31", "lang": "es"}
    assert c.post("/api/reports", json=body).json()["title"] == "Ventas y ganancias"
    f = c.post("/api/reports/file", json={**body, "format": "pdf"})
    assert f.status_code == 200 and f.content.startswith(b"%PDF")
    assert c.post("/api/reports/file", json={**body, "format": "xlsx"}).content.startswith(b"PK")
    assert c.post("/api/reports", json={**body, "end": "2025-01-01"}).status_code == 400
    assert c.post("/api/reports", json={**body, "kind": "nope"}).status_code == 422

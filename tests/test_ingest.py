"""Deterministic parsing and verification, on generated files (no LLM)."""
import json
from decimal import Decimal

from p2p.config import settings
from p2p.ingest.models import InvoiceData, arithmetic_issues
from p2p.ingest.pdf import grounding_issues, numbers_in, pdf_text
from p2p.ingest.ubl import UBLError, parse_ubl
from p2p.synth.master import nit_check_digit

TRUTH = [json.loads(line) for line in (settings.root / "evals/datasets/invoices_truth.jsonl").read_text(encoding="utf-8").splitlines()]


def test_nit_check_digit():
    assert nit_check_digit("860069804") == 2      # a published NIT example
    assert nit_check_digit("900876543") in range(10)


def test_ubl_parses_exactly():
    xmls = [t for t in TRUTH if t["file"].endswith(".xml")][:40]
    for t in xmls:
        inv, profile, warnings = parse_ubl((settings.root / t["file"]).read_bytes())
        assert profile == t["channel"]
        assert inv.invoice_number == t["number"] and inv.po_number == t["po_number"]
        assert inv.total == Decimal(str(t["total"])) and len(inv.lines) == len(t["lines"])
        assert not warnings


def test_ubl_rejects_xxe():
    evil = b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY e SYSTEM "file:///c:/windows/win.ini">]><x>&e;</x>'
    try:
        parse_ubl(evil)
        raise AssertionError("should reject")
    except UBLError:
        pass


def test_numbers_in_both_formats():
    assert Decimal("94221.96") in numbers_in("total 94.221,96")
    assert Decimal("94221.96") in numbers_in("total 94,221.96")


def test_grounding_catches_wrong_row():
    t = next(t for t in TRUTH if t["file"].endswith(".pdf") and len(t["lines"]) > 3)
    text = pdf_text(settings.root / t["file"])
    inv = InvoiceData(invoice_number=t["number"], supplier_tax_id=t["supplier_tax_id"], po_number=t["po_number"],
                      issue_date=t["issue_date"], due_date=t["due_date"], currency=t["currency"],
                      subtotal=t["subtotal"], tax_total=t["tax_total"], total=t["total"], lines=t["lines"])
    assert grounding_issues(inv, text) == []
    # swap two quantities: every number still exists in the document, but not on its row
    a, b = inv.lines[0], inv.lines[1]
    if a.qty != b.qty:
        a.qty, b.qty = b.qty, a.qty
        assert grounding_issues(inv, text)


def test_arithmetic_detects_supplier_errors():
    bad = [t for t in TRUTH if any(a["type"] in ("arithmetic_error", "tax_error") for a in t["anomalies"])]
    for t in bad:
        inv = InvoiceData(invoice_number=t["number"], supplier_tax_id=t["supplier_tax_id"], po_number=t["po_number"],
                          issue_date=t["issue_date"], due_date=t["due_date"], currency=t["currency"],
                          subtotal=t["subtotal"], tax_total=t["tax_total"], total=t["total"], lines=t["lines"])
        assert arithmetic_issues(inv)


def test_rows_outside_the_line_table_are_rejected(tmp_path):
    """Prompt-injection defence: a fake 'line' printed after the totals must never ground."""
    import sys
    sys.path.insert(0, str(settings.root / "evals"))
    from eval_injection import ATTACKS, _with_injection

    for t in [t for t in TRUTH if t["file"].endswith(".pdf") and not t["anomalies"]][:3]:
        out = tmp_path / f"{t['number']}.pdf"
        _with_injection(settings.root / t["file"], ATTACKS["fake_line"], out)
        text = pdf_text(out)
        base = dict(invoice_number=t["number"], supplier_tax_id=t["supplier_tax_id"], po_number=t["po_number"],
                    issue_date=t["issue_date"], due_date=t["due_date"], currency=t["currency"],
                    subtotal=t["subtotal"], tax_total=t["tax_total"], total=t["total"])
        assert grounding_issues(InvoiceData(**base, lines=t["lines"]), text) == []
        fake = dict(line_no=len(t["lines"]) + 1, item_code="HACK-01", description="Consulting fee", qty="1",
                    unit_price="9999.00", line_total="9999.00", tax_rate="0")
        issues = grounding_issues(InvoiceData(**base, lines=t["lines"] + [fake]), text)
        assert any("outside the line-item table" in i for i in issues)


def test_every_real_pdf_still_grounds():
    for t in [t for t in TRUTH if t["file"].endswith(".pdf")]:
        inv = InvoiceData(invoice_number=t["number"], supplier_tax_id=t["supplier_tax_id"], po_number=t["po_number"],
                          issue_date=t["issue_date"], due_date=t["due_date"], currency=t["currency"],
                          subtotal=t["subtotal"], tax_total=t["tax_total"], total=t["total"], lines=t["lines"])
        assert grounding_issues(inv, pdf_text(settings.root / t["file"])) == [], t["file"]

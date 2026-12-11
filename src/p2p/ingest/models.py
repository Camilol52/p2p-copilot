"""Canonical invoice model shared by every extractor (UBL, PDF+LLM)."""
from __future__ import annotations

from datetime import date
from decimal import Decimal

from pydantic import BaseModel, Field, field_validator

D2 = Decimal("0.01")


class InvoiceLine(BaseModel):
    line_no: int
    item_code: str | None = None
    description: str
    qty: Decimal = Field(gt=0)
    unit_price: Decimal = Field(ge=0)
    line_total: Decimal
    tax_rate: Decimal = Decimal(0)


class InvoiceData(BaseModel):
    invoice_number: str
    supplier_tax_id: str
    supplier_name: str | None = None
    po_number: str | None = None
    issue_date: date
    due_date: date | None = None
    currency: str = Field(min_length=3, max_length=3)
    subtotal: Decimal
    tax_total: Decimal
    total: Decimal
    lines: list[InvoiceLine] = Field(min_length=1)

    @field_validator("currency")
    @classmethod
    def _upper(cls, v: str) -> str:
        return v.upper()


def arithmetic_issues(inv: InvoiceData, tol: Decimal = Decimal("0.01")) -> list[str]:
    """Internal consistency of the document itself. An issue here is either an extraction error or a
    supplier error; the PDF pipeline tells them apart with the grounding check."""
    issues = []
    for ln in inv.lines:
        if abs((ln.qty * ln.unit_price).quantize(D2) - ln.line_total) > tol:
            issues.append(f"line {ln.line_no}: qty x unit_price = {(ln.qty * ln.unit_price).quantize(D2)} "
                          f"but line_total = {ln.line_total}")
    s = sum((ln.line_total for ln in inv.lines), Decimal(0))
    if abs(s - inv.subtotal) > tol:
        issues.append(f"sum of line totals = {s} but subtotal = {inv.subtotal}")
    if abs(inv.subtotal + inv.tax_total - inv.total) > tol:
        issues.append(f"subtotal + tax = {inv.subtotal + inv.tax_total} but total = {inv.total}")
    expected_tax = sum(((ln.line_total * ln.tax_rate / 100).quantize(D2) for ln in inv.lines), Decimal(0))
    if abs(expected_tax - inv.tax_total) > max(tol, Decimal("0.01") * len(inv.lines)):
        issues.append(f"tax by line rates = {expected_tax} but tax_total = {inv.tax_total}")
    return issues

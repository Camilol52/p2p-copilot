"""Writes UBL 2.1 invoices in two real-world profiles: Colombian DIAN and European Peppol BIS 3."""
from __future__ import annotations

import hashlib
from decimal import Decimal

from lxml import etree

NS = {
    None: "urn:oasis:names:specification:ubl:schema:xsd:Invoice-2",
    "cac": "urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2",
    "cbc": "urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2",
}
CAC, CBC = "{%s}" % NS["cac"], "{%s}" % NS["cbc"]


def _el(parent, tag: str, text=None, **attrs):
    e = etree.SubElement(parent, tag, {k: str(v) for k, v in attrs.items()})
    if text is not None:
        e.text = str(text)
    return e


def _amt(x: Decimal) -> str:
    return f"{x:.2f}"


def _party(parent, wrapper: str, name: str, tax_id: str, country: str, profile: str, address: str):
    party = _el(_el(parent, CAC + wrapper), CAC + "Party")
    if profile == "peppol":
        _el(party, CBC + "EndpointID", tax_id, schemeID="9920")
    _el(_el(party, CAC + "PartyName"), CBC + "Name", name)
    addr = _el(party, CAC + "PostalAddress")
    _el(addr, CBC + "StreetName", address)
    _el(_el(addr, CAC + "Country"), CBC + "IdentificationCode", country)
    pts = _el(party, CAC + "PartyTaxScheme")
    _el(pts, CBC + "RegistrationName", name)
    if profile == "dian" and country == "CO" and "-" in tax_id:
        nit, dv = tax_id.split("-")
        _el(pts, CBC + "CompanyID", nit, schemeAgencyID="195", schemeID=dv, schemeName="31")
    else:
        _el(pts, CBC + "CompanyID", tax_id)
    _el(_el(pts, CAC + "TaxScheme"), CBC + "ID", "01" if profile == "dian" else "VAT")


def write_ubl(inv: dict, profile: str) -> bytes:
    """inv: dict with number, issue_date, due_date, currency, po_number, supplier{...}, buyer{...}, lines[...],
    subtotal, tax_total, total. Line: line_no, item_code, description, qty, unit_price, line_total, tax_rate,
    tax_amount. Totals are written as given (they may contain deliberately injected supplier errors)."""
    root = etree.Element("Invoice", nsmap=NS)
    _el(root, CBC + "UBLVersionID", "UBL 2.1")
    if profile == "dian":
        _el(root, CBC + "CustomizationID", "10")
        _el(root, CBC + "ProfileID", "DIAN 2.1: Factura Electrónica de Venta")
        _el(root, CBC + "ProfileExecutionID", "1")
    else:
        _el(root, CBC + "CustomizationID",
            "urn:cen.eu:en16931:2017#compliant#urn:fdc:peppol.eu:2017:poacc:billing:3.0")
        _el(root, CBC + "ProfileID", "urn:fdc:peppol.eu:2017:poacc:billing:01:1.0")
    _el(root, CBC + "ID", inv["number"])
    if profile == "dian":
        cufe = hashlib.sha384(f"{inv['number']}{inv['issue_date']}{inv['total']}{inv['supplier']['tax_id']}"
                              .encode()).hexdigest()
        _el(root, CBC + "UUID", cufe, schemeID="1", schemeName="CUFE-SHA384")
    _el(root, CBC + "IssueDate", inv["issue_date"])
    _el(root, CBC + "DueDate", inv["due_date"])
    _el(root, CBC + "InvoiceTypeCode", "01" if profile == "dian" else "380")
    _el(root, CBC + "DocumentCurrencyCode", inv["currency"])
    _el(root, CBC + "LineCountNumeric", len(inv["lines"]))
    _el(_el(root, CAC + "OrderReference"), CBC + "ID", inv["po_number"])
    s, b = inv["supplier"], inv["buyer"]
    _party(root, "AccountingSupplierParty", s["name"], s["tax_id"], s["country"], profile, s["address"])
    _party(root, "AccountingCustomerParty", b["name"], b["tax_id"], b["country"], profile, b["address"])
    pm = _el(root, CAC + "PaymentTerms")
    _el(pm, CBC + "Note", f"{inv['payment_terms']} days")

    cur = inv["currency"]
    tt = _el(root, CAC + "TaxTotal")
    _el(tt, CBC + "TaxAmount", _amt(inv["tax_total"]), currencyID=cur)
    by_rate: dict[Decimal, list[Decimal]] = {}
    for ln in inv["lines"]:
        acc = by_rate.setdefault(ln["tax_rate"], [Decimal(0), Decimal(0)])
        acc[0] += ln["line_total"]
        acc[1] += ln["tax_amount"]
    for rate, (base, tax) in by_rate.items():
        sub = _el(tt, CAC + "TaxSubtotal")
        _el(sub, CBC + "TaxableAmount", _amt(base), currencyID=cur)
        _el(sub, CBC + "TaxAmount", _amt(tax), currencyID=cur)
        cat = _el(sub, CAC + "TaxCategory")
        _el(cat, CBC + "Percent", f"{rate:.2f}")
        _el(_el(cat, CAC + "TaxScheme"), CBC + "ID", "01" if profile == "dian" else "VAT")

    lmt = _el(root, CAC + "LegalMonetaryTotal")
    _el(lmt, CBC + "LineExtensionAmount", _amt(inv["subtotal"]), currencyID=cur)
    _el(lmt, CBC + "TaxExclusiveAmount", _amt(inv["subtotal"]), currencyID=cur)
    _el(lmt, CBC + "TaxInclusiveAmount", _amt(inv["total"]), currencyID=cur)
    _el(lmt, CBC + "PayableAmount", _amt(inv["total"]), currencyID=cur)

    for ln in inv["lines"]:
        il = _el(root, CAC + "InvoiceLine")
        _el(il, CBC + "ID", ln["line_no"])
        _el(il, CBC + "InvoicedQuantity", format(ln['qty'].normalize(), 'f'),
            unitCode="94" if profile == "dian" else "C62")
        _el(il, CBC + "LineExtensionAmount", _amt(ln["line_total"]), currencyID=cur)
        ltt = _el(il, CAC + "TaxTotal")
        _el(ltt, CBC + "TaxAmount", _amt(ln["tax_amount"]), currencyID=cur)
        lsub = _el(ltt, CAC + "TaxSubtotal")
        _el(lsub, CBC + "TaxableAmount", _amt(ln["line_total"]), currencyID=cur)
        _el(lsub, CBC + "TaxAmount", _amt(ln["tax_amount"]), currencyID=cur)
        lcat = _el(lsub, CAC + "TaxCategory")
        _el(lcat, CBC + "Percent", f"{ln['tax_rate']:.2f}")
        _el(_el(lcat, CAC + "TaxScheme"), CBC + "ID", "01" if profile == "dian" else "VAT")
        item = _el(il, CAC + "Item")
        _el(item, CBC + "Description", ln["description"])
        _el(_el(item, CAC + "SellersItemIdentification"), CBC + "ID", ln["item_code"])
        _el(_el(il, CAC + "Price"), CBC + "PriceAmount", f"{ln['unit_price']:.2f}", currencyID=cur)
    return etree.tostring(root, xml_declaration=True, encoding="UTF-8", pretty_print=True)

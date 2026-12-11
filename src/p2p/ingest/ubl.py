"""Deterministic UBL 2.1 parser (Colombian DIAN and European Peppol BIS 3 profiles). No AI involved:
structured data is read exactly, so this path has no extraction error."""
from __future__ import annotations

from decimal import Decimal

from lxml import etree

from p2p.ingest.models import InvoiceData, InvoiceLine
from p2p.synth.master import nit_check_digit

NS = {
    "inv": "urn:oasis:names:specification:ubl:schema:xsd:Invoice-2",
    "cac": "urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2",
    "cbc": "urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2",
}


class UBLError(ValueError):
    pass


def _txt(node, path: str, required: bool = True) -> str | None:
    v = node.findtext(path, namespaces=NS)
    if v is None or not v.strip():
        if required:
            raise UBLError(f"missing {path}")
        return None
    return v.strip()


def detect_profile(root) -> str:
    cust = root.findtext("cbc:CustomizationID", namespaces=NS) or ""
    prof = root.findtext("cbc:ProfileID", namespaces=NS) or ""
    if "DIAN" in prof:
        return "ubl_dian"
    if "peppol" in cust or "en16931" in cust:
        return "ubl_peppol"
    return "ubl_generic"


def parse_ubl(data: bytes) -> tuple[InvoiceData, str, list[str]]:
    """Returns (invoice, profile, warnings)."""
    parser = etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=False)  # XXE-safe
    try:
        root = etree.fromstring(data, parser)
    except etree.XMLSyntaxError as e:
        raise UBLError(f"invalid XML: {e}") from e
    if etree.QName(root).namespace != NS["inv"]:
        raise UBLError("not a UBL 2.1 Invoice document")
    warnings: list[str] = []
    profile = detect_profile(root)
    sup = root.find("cac:AccountingSupplierParty/cac:Party", NS)
    if sup is None:
        raise UBLError("missing supplier party")
    cid = sup.find("cac:PartyTaxScheme/cbc:CompanyID", NS)
    if cid is None or not (cid.text or "").strip():
        raise UBLError("missing supplier tax id")
    tax_id = cid.text.strip()
    if cid.get("schemeName") == "31":  # Colombian NIT: verification digit travels in schemeID
        dv = cid.get("schemeID")
        if dv is not None and int(dv) != nit_check_digit(tax_id):
            warnings.append(f"NIT {tax_id} has an invalid verification digit {dv}")
        tax_id = f"{tax_id}-{dv}" if dv is not None else tax_id
    lines = []
    for il in root.findall("cac:InvoiceLine", NS):
        pct = il.findtext("cac:TaxTotal/cac:TaxSubtotal/cac:TaxCategory/cbc:Percent", namespaces=NS) \
            or il.findtext("cac:Item/cac:ClassifiedTaxCategory/cbc:Percent", namespaces=NS) or "0"
        lines.append(InvoiceLine(
            line_no=int(_txt(il, "cbc:ID")),
            item_code=_txt(il, "cac:Item/cac:SellersItemIdentification/cbc:ID", required=False),
            description=_txt(il, "cac:Item/cbc:Description", required=False)
            or _txt(il, "cac:Item/cbc:Name"),
            qty=Decimal(_txt(il, "cbc:InvoicedQuantity")),
            unit_price=Decimal(_txt(il, "cac:Price/cbc:PriceAmount")),
            line_total=Decimal(_txt(il, "cbc:LineExtensionAmount")),
            tax_rate=Decimal(pct),
        ))
    lmt = "cac:LegalMonetaryTotal/"
    subtotal = Decimal(_txt(root, lmt + "cbc:TaxExclusiveAmount", required=False)
                       or _txt(root, lmt + "cbc:LineExtensionAmount"))
    total = Decimal(_txt(root, lmt + "cbc:PayableAmount"))
    tax_total = Decimal(_txt(root, "cac:TaxTotal/cbc:TaxAmount", required=False) or "0")
    inv = InvoiceData(
        invoice_number=_txt(root, "cbc:ID"),
        supplier_tax_id=tax_id,
        supplier_name=_txt(sup, "cac:PartyName/cbc:Name", required=False),
        po_number=_txt(root, "cac:OrderReference/cbc:ID", required=False),
        issue_date=_txt(root, "cbc:IssueDate"),
        due_date=_txt(root, "cbc:DueDate", required=False),
        currency=_txt(root, "cbc:DocumentCurrencyCode"),
        subtotal=subtotal, tax_total=tax_total, total=total, lines=lines,
    )
    return inv, profile, warnings

"""Writes text PDF invoices (each supplier with its own layout and language) and contract/policy documents."""
from __future__ import annotations

from decimal import Decimal
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import LETTER
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

STYLES = getSampleStyleSheet()
SMALL = ParagraphStyle("small", parent=STYLES["Normal"], fontSize=8.5, leading=11)


def _money(x: Decimal, cur: str, lang: str) -> str:
    s = f"{x:,.2f}"
    if lang == "es" and cur != "MXN":
        s = s.replace(",", "X").replace(".", ",").replace("X", ".")
    return s


LABELS = {
    "en": dict(title="COMMERCIAL INVOICE", number="Invoice No.", date="Invoice date", due="Due date",
               po="Customer PO", bill="Bill to", tax="Tax ID", code="Item", desc="Description", qty="Qty",
               price="Unit price", amount="Amount", subtotal="Subtotal", taxl="Sales tax", total="TOTAL DUE",
               terms="Payment terms: {n} days net. Currency: {c}."),
    "es": dict(title="FACTURA", number="Folio", date="Fecha de emisión", due="Fecha de vencimiento",
               po="Orden de compra", bill="Facturar a", tax="RFC / NIT", code="Clave", desc="Descripción",
               qty="Cant.", price="P. unitario", amount="Importe", subtotal="Subtotal", taxl="IVA",
               total="TOTAL", terms="Condiciones de pago: {n} días. Moneda: {c}."),
}


def write_invoice_pdf(inv: dict, path: Path, lang: str, layout: int) -> None:
    L = LABELS[lang]
    cur = inv["currency"]
    doc = SimpleDocTemplate(str(path), pagesize=LETTER, leftMargin=18 * mm, rightMargin=18 * mm,
                            topMargin=15 * mm, bottomMargin=15 * mm,
                            title=f"{L['title']} {inv['number']}", author=inv["supplier"]["name"])
    s, b = inv["supplier"], inv["buyer"]
    story = []
    head = [
        Paragraph(f"<b>{s['name']}</b><br/>{s['address']}<br/>{L['tax']}: {s['tax_id']}<br/>{s['email']}", SMALL),
        Paragraph(f"<b>{L['title']}</b><br/>{L['number']}: <b>{inv['number']}</b><br/>"
                  f"{L['date']}: {inv['issue_date']}<br/>{L['due']}: {inv['due_date']}<br/>"
                  f"{L['po']}: {inv['po_number']}", SMALL),
    ]
    if layout == 1:
        head.reverse()
    t = Table([head], colWidths=[95 * mm, 80 * mm])
    t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP")]))
    story += [t, Spacer(1, 6 * mm),
              Paragraph(f"<b>{L['bill']}:</b> {b['name']} — {L['tax']}: {b['tax_id']} — {b['address']}", SMALL),
              Spacer(1, 5 * mm)]
    rows = [[L["code"], L["desc"], L["qty"], L["price"], L["amount"]]]
    for ln in inv["lines"]:
        rows.append([ln["item_code"], Paragraph(ln["description"], SMALL), format(ln['qty'].normalize(), 'f'),
                     _money(ln["unit_price"], cur, lang), _money(ln["line_total"], cur, lang)])
    lt = Table(rows, colWidths=[22 * mm, 80 * mm, 16 * mm, 27 * mm, 30 * mm], repeatRows=1)
    lt.setStyle(TableStyle([
        ("FONTSIZE", (0, 0), (-1, -1), 8.5),
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1f3b57" if layout == 0 else "#7a4b12")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("ALIGN", (2, 1), (-1, -1), "RIGHT"),
        ("GRID", (0, 0), (-1, -1), 0.25, colors.grey),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
    ]))
    story += [lt, Spacer(1, 5 * mm)]
    tax_label = L["taxl"] + (f" ({inv['lines'][0]['tax_rate']:.0f}%)" if inv["lines"] else "")
    tot = Table([[L["subtotal"], f"{cur} {_money(inv['subtotal'], cur, lang)}"],
                 [tax_label, f"{cur} {_money(inv['tax_total'], cur, lang)}"],
                 [L["total"], f"{cur} {_money(inv['total'], cur, lang)}"]],
                colWidths=[40 * mm, 45 * mm], hAlign="RIGHT")
    tot.setStyle(TableStyle([("FONTSIZE", (0, 0), (-1, -1), 9), ("ALIGN", (1, 0), (1, -1), "RIGHT"),
                             ("FONTNAME", (0, 2), (-1, 2), "Helvetica-Bold"),
                             ("LINEABOVE", (0, 2), (-1, 2), 0.8, colors.black)]))
    story += [tot, Spacer(1, 8 * mm), Paragraph(L["terms"].format(n=inv["payment_terms"], c=cur), SMALL)]
    doc.build(story)


def write_document_pdf(title: str, sections: list[tuple[str, str]], path: Path, author: str) -> None:
    """sections: (heading, body). Body may contain simple <br/> and <b> markup; tables as preformatted text."""
    doc = SimpleDocTemplate(str(path), pagesize=LETTER, leftMargin=22 * mm, rightMargin=22 * mm,
                            topMargin=20 * mm, bottomMargin=20 * mm, title=title, author=author)
    body = ParagraphStyle("body", parent=STYLES["Normal"], fontSize=10, leading=14, spaceAfter=6)
    story = [Paragraph(title, STYLES["Title"]), Spacer(1, 4 * mm)]
    for heading, text in sections:
        story.append(Paragraph(heading, STYLES["Heading3"]))
        if isinstance(text, list):  # table rows
            t = Table(text, repeatRows=1, hAlign="LEFT")
            t.setStyle(TableStyle([("FONTSIZE", (0, 0), (-1, -1), 8.5), ("GRID", (0, 0), (-1, -1), 0.25, colors.grey),
                                   ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e8e8e8"))]))
            story.append(t)
        else:
            story.append(Paragraph(text, body))
    doc.build(story)

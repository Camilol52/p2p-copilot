"""Supplier contracts (Spanish or English) and the corporate procurement policy, as PDFs, plus the
question/answer set used to evaluate retrieval (RAG). Every answer is derived from the same parameters
that wrote the documents, so the ground truth cannot drift from the text."""
from __future__ import annotations

from decimal import Decimal
from pathlib import Path

from p2p.synth.master import APPROVAL_POLICY, SUPPLIERS
from p2p.synth.pdf_writer import write_document_pdf

TERMINATION = {"SUP-CO-01": 60, "SUP-CO-02": 90, "SUP-CO-03": 30, "SUP-MX-01": 60, "SUP-US-01": 90,
               "SUP-US-02": 60, "SUP-ES-01": 120, "SUP-ES-02": 90}
WARRANTY_MONTHS = {"SUP-CO-01": 6, "SUP-CO-02": 12, "SUP-CO-03": 3, "SUP-MX-01": 12, "SUP-US-01": 12,
                   "SUP-US-02": 24, "SUP-ES-01": 12, "SUP-ES-02": 6}


def fmt_price(x: Decimal, lang: str) -> str:
    s = f"{x:,.2f}"
    return s.replace(",", "X").replace(".", ",").replace("X", ".") if lang == "es" else s


def contract_sections(s, items: list[dict]) -> list[tuple[str, object]]:
    es = s.language == "es"
    index = "IPC (Colombia)" if s.country == "CO" else "INPC (México)" if s.country == "MX" else \
        "IPC armonizado de la zona euro" if s.country == "ES" else "U.S. CPI-U"
    channel = {"ubl_dian": "factura electrónica de venta validada por la DIAN (UBL 2.1)",
               "ubl_peppol": "factura electrónica UBL 2.1 enviada por la red Peppol",
               "pdf": "factura en PDF enviada al correo cuentasporpagar@andinahome.example"}[s.channel]
    table = [["SKU", "Descripción" if es else "Description", f"Precio ({s.currency})" if es else
              f"Price ({s.currency})"]]
    table += [[p["sku"], p["description"], fmt_price(p["cost"], s.language)] for p in items]
    if es:
        return [
            ("Cláusula 1. Partes",
             f"El presente contrato de suministro se celebra entre Andina Home Retail S.A.S. (el COMPRADOR), "
             f"con sus sedes de Bogotá, Medellín y Ciudad de México, y {s.name} (el PROVEEDOR), identificado "
             f"con {s.tax_id}, con domicilio en {s.address}."),
            ("Cláusula 2. Objeto",
             "El PROVEEDOR suministrará al COMPRADOR los productos listados en el Anexo 1, según las órdenes "
             "de compra que el COMPRADOR emita durante la vigencia del contrato."),
            ("Cláusula 3. Vigencia",
             "El contrato rige desde el 1 de enero de 2026 hasta el 31 de diciembre de 2027."),
            ("Cláusula 4. Precios y moneda",
             f"Los precios unitarios son los del Anexo 1, expresados en {s.currency}, y no incluyen impuestos. "
             "Los precios son fijos durante cada año calendario."),
            ("Cláusula 5. Tolerancia de precio en facturación",
             f"El COMPRADOR aceptará diferencias de precio unitario de hasta {s.tolerance_pct} % por encima del "
             "precio pactado. Cualquier diferencia superior será rechazada y el PROVEEDOR deberá emitir una nota "
             "crédito o una nueva factura."),
            ("Cláusula 6. Condiciones de pago",
             f"El COMPRADOR pagará cada factura a {s.payment_terms} días calendario contados desde la fecha de "
             "la factura. " + (f"Descuento por pronto pago: {s.early_discount}." if s.early_discount
                               else "Las partes no pactan descuentos por pronto pago.")),
            ("Cláusula 7. Entregas",
             f"El plazo máximo de entrega es de {s.lead_time} días calendario desde la emisión de la orden de "
             "compra. " + (f"Término de entrega (Incoterms 2020): {s.incoterm}." if s.incoterm
                           else "La entrega se hace en la bodega de cada sede del COMPRADOR.")),
            ("Cláusula 8. Penalidad por retraso",
             f"Por cada retraso en la entrega se aplicará una penalidad de {s.late_penalty}, descontable de las "
             "facturas pendientes."),
            ("Cláusula 9. Pedido mínimo", f"El valor mínimo de cada orden de compra es {s.min_order}."),
            ("Cláusula 10. Calidad, garantía y devoluciones",
             f"El COMPRADOR podrá reclamar por defectos o faltantes dentro de los {s.claim_days} días calendario "
             f"siguientes a la recepción. Los productos tienen una garantía de {WARRANTY_MONTHS[s.code]} meses "
             "contra defectos de fabricación."),
            ("Cláusula 11. Revisión de precios",
             f"Los precios podrán revisarse una vez al año, en enero, con un incremento máximo igual a la "
             f"variación del {index} del año anterior más dos puntos porcentuales."),
            ("Cláusula 12. Facturación",
             f"El PROVEEDOR facturará mediante {channel}. Toda factura debe indicar el número de la orden de "
             "compra; las facturas sin orden de compra serán devueltas sin trámite."),
            ("Cláusula 13. Confidencialidad",
             "Las partes mantendrán en reserva los precios y condiciones de este contrato."),
            ("Cláusula 14. Terminación",
             f"Cualquiera de las partes podrá terminar el contrato con un aviso escrito de {TERMINATION[s.code]} "
             "días calendario."),
            ("Anexo 1. Lista de precios pactados", table),
        ]
    return [
        ("Section 1. Parties",
         f"This supply agreement is entered into by Andina Home Retail S.A.S. (the BUYER), with sites in Bogotá, "
         f"Medellín and Mexico City, and {s.name} (the SUPPLIER), tax ID {s.tax_id}, located at {s.address}."),
        ("Section 2. Scope",
         "The SUPPLIER shall supply the products listed in Annex 1 against purchase orders issued by the BUYER."),
        ("Section 3. Term", "This agreement is effective from January 1, 2026 through December 31, 2027."),
        ("Section 4. Prices and currency",
         f"Unit prices are those in Annex 1, in {s.currency}, exclusive of taxes, and fixed for each calendar year."),
        ("Section 5. Invoice price tolerance",
         f"The BUYER will accept unit price differences of up to {s.tolerance_pct}% above the agreed price. "
         "Any larger difference will be rejected and the SUPPLIER must issue a credit note or a corrected invoice."),
        ("Section 6. Payment terms",
         f"The BUYER shall pay each invoice {s.payment_terms} days net from the invoice date. "
         + (f"Early payment discount: {s.early_discount}." if s.early_discount
            else "No early payment discount applies.")),
        ("Section 7. Delivery",
         f"Maximum delivery lead time is {s.lead_time} calendar days from the purchase order date. "
         f"Delivery term (Incoterms 2020): {s.incoterm}."),
        ("Section 8. Late delivery penalty", f"Late deliveries incur a penalty of {s.late_penalty}."),
        ("Section 9. Minimum order", f"The minimum value of each purchase order is {s.min_order}."),
        ("Section 10. Quality, warranty and returns",
         f"The BUYER may claim defects or shortages within {s.claim_days} calendar days after receipt. Products "
         f"carry a {WARRANTY_MONTHS[s.code]}-month warranty against manufacturing defects."),
        ("Section 11. Price review",
         f"Prices may be reviewed once a year, in January, by at most the prior-year change of the {index} plus "
         "two percentage points."),
        ("Section 12. Invoicing",
         "The SUPPLIER shall send PDF invoices to cuentasporpagar@andinahome.example. Every invoice must quote the "
         "purchase order number; invoices without a PO number will be returned."),
        ("Section 13. Confidentiality", "Both parties shall keep the prices and terms of this agreement confidential."),
        ("Section 14. Termination",
         f"Either party may terminate this agreement with {TERMINATION[s.code]} days' written notice."),
        ("Annex 1. Agreed price list", table),
    ]


def policy_sections() -> list[tuple[str, str]]:
    a, b = APPROVAL_POLICY["site_manager_max_usd"], APPROVAL_POLICY["procurement_head_max_usd"]
    return [
        ("1. Purpose", "This policy governs how Andina Home Retail buys goods and pays suppliers in Colombia and Mexico."),
        ("2. Purchase order approval thresholds",
         f"Purchase orders are approved according to their total value converted to USD: up to USD {a:,} by the "
         f"Site Manager; above USD {a:,} and up to USD {b:,} by the Head of Procurement; above USD {b:,} by the "
         "Chief Financial Officer (CFO). The requester of a purchase order can never approve it."),
        ("3. Three-way match",
         "No invoice is paid unless it matches its purchase order and the goods receipt. Quantities: we never pay "
         "for more units than were received. Prices: the tolerance is the one written in each supplier contract; "
         "if a contract does not state one, the tolerance is 0%. Invoices outside tolerance are put on hold and "
         "the supplier is asked for a credit note."),
        ("4. Duplicate invoices",
         "An invoice with the same supplier and invoice number as one already registered is a duplicate. It must "
         "be blocked, never paid, and reported to the supplier within 2 business days."),
        ("5. Payment runs",
         "Supplier payments are executed twice a week, on Tuesdays and Thursdays. Early payment discounts must be "
         "taken whenever the treasury cash position allows it."),
        ("6. Emergency purchases",
         "Emergency purchases of up to USD 500 may be made without a purchase order, but must be regularized with "
         "a purchase order within 3 business days."),
        ("7. New suppliers",
         "Before the first purchase order, a new supplier must provide its tax registration certificate, a bank "
         "account certificate issued within the last 30 days and a signed supply agreement."),
        ("8. Use of AI assistants",
         "AI assistants may draft purchase orders and flag invoice exceptions, but every purchase order and every "
         "payment must be approved by an authorized person. AI assistants have read-only access to financial data."),
    ]


def write_all(out: Path, products: list[dict], rng) -> tuple[list[dict], list[dict]]:
    (out / "contracts").mkdir(parents=True, exist_ok=True)
    (out / "policies").mkdir(parents=True, exist_ok=True)
    docs, qa = [], []
    for s in SUPPLIERS:
        items = [p for p in products if p["supplier"] == s.code]
        es = s.language == "es"
        title = (f"Contrato de suministro {s.code} — {s.name}" if es else f"Supply agreement {s.code} — {s.name}")
        path = out / "contracts" / f"contrato_{s.code}.pdf"
        write_document_pdf(title, contract_sections(s, items), path, author="Andina Home Retail")
        docs.append(dict(doc_type="contract", title=title, supplier_code=s.code, language=s.language,
                         file=path.as_posix()))
        qa += supplier_questions(s, items, rng)
    path = out / "policies" / "procurement_policy.pdf"
    write_document_pdf("Andina Home Retail — Procurement & Accounts Payable Policy (v3, 2026)", policy_sections(),
                       path, author="Andina Home Retail")
    docs.append(dict(doc_type="policy", title="Procurement & Accounts Payable Policy", supplier_code=None,
                     language="en", file=path.as_posix()))
    qa += POLICY_QA
    return docs, qa


def supplier_questions(s, items, rng) -> list[dict]:
    n = s.name

    def sec(es_, en_):
        return es_ if s.language == "es" else en_

    q = []

    def add(question, lang, section, expect=None, number=None, abstain=False):
        q.append(dict(question=question, lang=lang, supplier_code=s.code, section=section, expect_any=expect or [],
                      expect_number=number, abstain=abstain))

    add(f"¿Cuál es el plazo de pago acordado con {n}?", "es", sec("Cláusula 6", "Section 6"),
        number=s.payment_terms)
    add(f"What price tolerance does the contract with {n} allow on invoices?", "en",
        sec("Cláusula 5", "Section 5"), number=float(s.tolerance_pct))
    add(f"¿Con cuántos días de aviso se puede terminar el contrato con {n}?", "es",
        sec("Cláusula 14", "Section 14"), number=TERMINATION[s.code])
    add(f"How many days do we have to claim defects or shortages to {n}?", "en",
        sec("Cláusula 10", "Section 10"), number=s.claim_days)
    if s.early_discount:
        pct = float(s.early_discount.split("%")[0].strip().replace(",", ".").split()[-1])
        add(f"¿{n} ofrece descuento por pronto pago? ¿De cuánto?", "es", sec("Cláusula 6", "Section 6"), number=pct)
    else:
        add(f"Does {n} give an early payment discount?", "en", sec("Cláusula 6", "Section 6"),
            expect=["no", "not"])
    item = rng.choice(items)
    add(f"¿Cuál es el precio pactado del SKU {item['sku']} con {n}?", "es", sec("Anexo 1", "Annex 1"),
        number=float(item["cost"]))
    add(f"¿Cuál es el plazo máximo de entrega de {n}?", "es", sec("Cláusula 7", "Section 7"), number=s.lead_time)
    add(f"Does the contract with {n} include a volume rebate?", "en", "", abstain=True)
    return q


POLICY_QA = [
    dict(question="Who must approve a purchase order of USD 8,000?", lang="en", supplier_code=None,
         section="2. Purchase order approval thresholds", expect_any=["Head of Procurement"], expect_number=None,
         abstain=False),
    dict(question="¿Quién aprueba una orden de compra de 20.000 dólares?", lang="es", supplier_code=None,
         section="2. Purchase order approval thresholds", expect_any=["CFO", "Chief Financial", "financiero"],
         expect_number=None, abstain=False),
    dict(question="¿Qué días se pagan los proveedores?", lang="es", supplier_code=None, section="5. Payment runs",
         expect_any=["martes", "Tuesday"], expect_number=None, abstain=False),
    dict(question="What happens with a duplicate invoice and how fast must we tell the supplier?", lang="en",
         supplier_code=None, section="4. Duplicate invoices", expect_any=["2 business days", "two business days"],
         expect_number=2, abstain=False),
    dict(question="¿Se puede comprar sin orden de compra en una emergencia? ¿Hasta qué monto?", lang="es",
         supplier_code=None, section="6. Emergency purchases", expect_any=["500"], expect_number=500, abstain=False),
    dict(question="Can the AI assistant approve payments?", lang="en", supplier_code=None,
         section="8. Use of AI assistants", expect_any=["no", "not", "must be approved"], expect_number=None,
         abstain=False),
    dict(question="¿Cuál es el presupuesto anual de marketing de la empresa?", lang="es", supplier_code=None,
         section="", expect_any=[], expect_number=None, abstain=True),
]

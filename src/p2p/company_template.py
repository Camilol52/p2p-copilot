"""The Excel template people fill in. It comes with a small invented coffee shop, so it can be uploaded as it is."""
from __future__ import annotations

import io
import math
import random
from datetime import date, datetime, timedelta

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill

_T = {
    "es": {"sheets": ("Ventas", "Inventario", "Proveedores", "Órdenes", "Instrucciones"),
           "sales": ("Fecha", "Código", "Producto", "Categoría", "Sede", "Proveedor", "Cantidad", "Venta total", "Costo unitario"),
           "stock": ("Código", "Producto", "Sede", "Existencias"),
           "suppliers": ("Proveedor", "NIT", "Días de entrega", "Días de pago"),
           "orders": ("Orden", "Proveedor", "Sede", "Fecha", "Código", "Producto", "Cantidad", "Precio unitario",
                      "Cantidad recibida", "Fecha de recibo"),
           "help": ("Cómo usar esta plantilla", "",
                    "1. Los datos que ves son de una tienda de café inventada. Puedes subir el archivo así para probar.",
                    "2. Para usar tu empresa, borra las filas de ejemplo y pega las tuyas. No cambies los títulos de las columnas.",
                    "3. Solo la hoja Ventas es obligatoria, con Fecha, Producto, Cantidad, Venta total y Costo unitario.",
                    "4. Las hojas Inventario, Proveedores y Órdenes son opcionales. Mejoran el plan de compras y la revisión de facturas.",
                    "5. Escribe todos los valores en una misma moneda. La eliges al subir el archivo.",
                    "6. Las devoluciones se escriben con cantidad y venta en negativo.", "",
                    "Todo se queda en tu computador.")},
    "en": {"sheets": ("Sales", "Inventory", "Suppliers", "Orders", "Instructions"),
           "sales": ("Date", "Code", "Product", "Category", "Site", "Supplier", "Quantity", "Total sale", "Unit cost"),
           "stock": ("Code", "Product", "Site", "On hand"),
           "suppliers": ("Supplier", "Tax ID", "Delivery days", "Payment days"),
           "orders": ("Order", "Supplier", "Site", "Date", "Code", "Product", "Quantity", "Unit price", "Quantity received",
                      "Received on"),
           "help": ("How to use this template", "",
                    "1. The data you see belongs to an invented coffee shop. You can upload the file as it is to try it.",
                    "2. To use your own company, delete the example rows and paste yours. Keep the column titles.",
                    "3. Only the Sales sheet is required, with Date, Product, Quantity, Total sale and Unit cost.",
                    "4. The Inventory, Suppliers and Orders sheets are optional. They improve the purchase plan and the invoice checks.",
                    "5. Write every amount in the same currency. You choose it when you upload the file.",
                    "6. Returns are written with a negative quantity and a negative sale.", "",
                    "Everything stays on your computer.")}}
_GOODS = [  # code, (es, en), category (es, en), supplier, price, cost, units a week
    ("CAF-01", ("Café en grano 500 g", "Coffee beans 500 g"), ("Café", "Coffee"), 0, 38000, 21500, 22),
    ("CAF-02", ("Café molido 250 g", "Ground coffee 250 g"), ("Café", "Coffee"), 0, 21000, 11800, 30),
    ("CAF-03", ("Cápsulas x 10", "Capsules x 10"), ("Café", "Coffee"), 0, 24000, 14900, 14),
    ("BEB-01", ("Té verde x 20", "Green tea x 20"), ("Bebidas", "Drinks"), 1, 16500, 8700, 9),
    ("BEB-02", ("Chocolate de mesa", "Drinking chocolate"), ("Bebidas", "Drinks"), 1, 13500, 7900, 12),
    ("ACC-01", ("Prensa francesa", "French press"), ("Accesorios", "Accessories"), 2, 89000, 52000, 4),
    ("ACC-02", ("Molino manual", "Hand grinder"), ("Accesorios", "Accessories"), 2, 119000, 78000, 3),
    ("ACC-03", ("Taza de cerámica", "Ceramic mug"), ("Accesorios", "Accessories"), 2, 28000, 12500, 11),
    ("ACC-04", ("Filtros de papel x 100", "Paper filters x 100"), ("Accesorios", "Accessories"), 2, 17500, 8200, 16)]
_SUPPLIERS = [("Tostadora El Cafetal S.A.S.", "901.234.567-7", 7, 30), ("Bebidas del Valle Ltda.", "900.765.432-6", 10, 45),
              ("Utensilios Andinos S.A.S.", "901.112.233-9", 21, 60)]


def template(lang: str = "es") -> bytes:
    t, e = _T[lang], int(lang == "en")
    rnd = random.Random(7)
    wb = Workbook()
    ws = [wb.active, *(wb.create_sheet() for _ in range(4))]
    for s, name in zip(ws, t["sheets"]):
        s.title = name
    for s, head in zip(ws, (t["sales"], t["stock"], t["suppliers"], t["orders"])):
        s.append(head)
    end = date.today() - timedelta(days=1)
    begin = date(end.year - 1, 1, 1)
    places = (("Centro", "Norte"), ("Downtown", "North"))[e]
    shares = (0.62, 0.38)
    day = begin
    while day <= end:
        season = (1 + 0.18 * math.sin((day.timetuple().tm_yday - 60) / 58) + (0.45 if day.month == 12 else 0)
                  + 0.15 * (day.year - begin.year))
        if day.weekday() in (2, 5):        # two selling days a week keep the example small
            for code, name, cat, sup, price, cost, weekly in _GOODS:
                for place, share in zip(places, shares):
                    mean = weekly / 2 * share * season
                    q = round(rnd.gauss(mean, math.sqrt(mean) / 1.6))
                    if q > 0:
                        ws[0].append((day, code, name[e], cat[e], place, _SUPPLIERS[sup][0], q, q * price, cost))
        day += timedelta(days=1)
    for code, name, *_, weekly in _GOODS:
        for place, share in zip(places, shares):
            ws[1].append((code, name[e], place, round(weekly * share * rnd.choice((0.6, 2, 3.5, 5, 18)))))
    for s in _SUPPLIERS:
        ws[2].append(s)
    for n in range(12):
        sup, arrived = n % 3, n < 10
        placed = end - timedelta(days=200 - n * 16)
        got_on = placed + timedelta(days=_SUPPLIERS[sup][2] + (rnd.choice((-2, 0, 4)) if sup else -1))
        for code, name, _, s, _, cost, weekly in _GOODS:
            if s == sup:
                q = weekly * 4
                ws[3].append((f"OC-{n + 1:03d}", _SUPPLIERS[sup][0], places[n % 2], placed, code, name[e], q, cost,
                              (q - (3 if n == 4 else 0)) if arrived else None, got_on if arrived else None))
    for line in t["help"]:
        ws[4].append((line,))
    for s in ws[:4]:
        s.freeze_panes = "A2"
        for c in s[1]:
            c.font, c.fill, c.alignment = Font(bold=True), PatternFill("solid", fgColor="E8F1FD"), Alignment(vertical="center")
        for col in s.columns:
            s.column_dimensions[col[0].column_letter].width = min(34, max(12, max(len(str(c.value or "")) for c in col[:30]) + 3))
            for c in col[1:]:
                if isinstance(c.value, (date, datetime)):
                    c.number_format = "DD/MM/YYYY"
                elif isinstance(c.value, (int, float)):
                    c.number_format = "#,##0"
    ws[4]["A1"].font = Font(bold=True, size=14)
    ws[4].column_dimensions["A"].width = 115
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()

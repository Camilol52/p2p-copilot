"""Reads and checks a person's workbook (or a CSV with the sales). Nothing is stored here.

Only the sales sheet is required. Either the whole file is right, or the person gets a list of what to fix with the row
numbers they see in Excel. Nothing is guessed silently: what had to be assumed comes back as a note.
"""
from __future__ import annotations

import csv
import io
import math
import re
import zipfile
from collections import defaultdict
from datetime import date, datetime, timedelta

from openpyxl import load_workbook

from p2p.workspace import plain

MAX_BYTES, MAX_ROWS, MAX_UNZIPPED, MAX_ERRORS = 15 * 1024 * 1024, 200_000, 250 * 1024 * 1024, 15
MAX_PRODUCTS, MAX_SITES = 3000, 12
LEAD_DAYS = 14

# field -> accepted headers, already in plain form (no accents, lower case)
SALES = {
    "date": "fecha|dia|fecha de venta|fecha venta|date|day|sale date",
    "product": "producto|nombre|articulo|item|descripcion|nombre del producto|product|product name|description",
    "sku": "codigo|sku|referencia|ref|codigo del producto|code|product code",
    "category": "categoria|linea|grupo|category",
    "site": "sede|tienda|punto de venta|sucursal|local|site|store|branch|location",
    "supplier": "proveedor|supplier|vendor",
    "qty": "cantidad|unidades|cant|quantity|units|qty",
    "total": "venta total|total|valor venta|ventas|valor total|ingresos|total venta|total sale|sales|revenue|total sales|amount",
    "cost": "costo unitario|costo|costo por unidad|unit cost|cost|cost per unit",
}
STOCK = {"product": SALES["product"], "sku": SALES["sku"], "site": SALES["site"],
         "on_hand": "existencias|stock|inventario|cantidad|en bodega|disponible|on hand|quantity|units in stock"}
SUPPLIERS = {"supplier": "proveedor|nombre|supplier|name|vendor", "tax_id": "nit|identificacion|rut|rfc|tax id|nif",
             "lead": "dias de entrega|entrega|tiempo de entrega|lead time|lead time days|delivery days",
             "terms": "dias de pago|plazo de pago|pago|payment terms|payment days|payment terms days"}
ORDERS = {"po": "orden|numero de orden|orden de compra|order|order number|po|purchase order",
          "supplier": SALES["supplier"], "site": SALES["site"],
          "date": "fecha|fecha de pedido|fecha pedido|order date|date", "product": SALES["product"], "sku": SALES["sku"],
          "qty": "cantidad|cantidad pedida|unidades|quantity|quantity ordered|units|qty",
          "price": "precio unitario|precio|unit price|price",
          "received": "cantidad recibida|recibido|quantity received|received",
          "received_on": "fecha de recibo|fecha recibo|fecha de entrega|received on|received date|delivery date"}
SHEETS = {"sales": "ventas|sales", "stock": "inventario|inventory|stock", "suppliers": "proveedores|suppliers",
          "orders": "ordenes|ordenes de compra|orders|purchase orders"}


class ImportProblem(ValueError):
    """What is wrong with the file, as a list of (english, spanish) messages."""

    def __init__(self, problems: list[tuple[str, str]]):
        super().__init__(problems[0][0])
        self.problems = problems


# ---------------------------------------------------------------- cells, the way people type them
def to_number(v) -> float | None:
    """1234.5 | '1.234,50' | '$ 1,234.50' | '25.000' -> number. None when the cell is empty or is not a number."""
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v) if math.isfinite(v) else None
    s = re.sub(r"(?i)cop|usd|mxn|eur|[\s$€]", "", str(v))
    if not re.fullmatch(r"-?\d[\d.,]*", s):
        return None
    last = max(s.rfind("."), s.rfind(","))
    if last >= 0:
        sep, other = s[last], "," if s[last] == "." else "."
        if re.fullmatch(rf"-?[1-9]\d{{0,2}}(?:\{sep}\d{{3}})+", s):     # 25.000 and 1.200.000 are thousands
            s = s.replace(sep, "")
        elif s.count(sep) > 1:
            return None
        else:
            s = s.replace(other, "").replace(sep, ".")
    try:
        return float(s)
    except ValueError:
        return None


def to_date(v) -> date | None:
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    s = re.split(r"[ T]", str(v or "").strip())[0]
    for f in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%Y/%m/%d", "%d/%m/%y", "%d.%m.%Y"):     # day first, as in Colombia
        try:
            return datetime.strptime(s, f).date()
        except ValueError:
            continue
    return None


def text(v, limit: int = 120) -> str:
    if isinstance(v, float) and v.is_integer():
        v = int(v)                                        # a code typed as a number: 1001, not 1001.0
    return re.sub(r"\s+", " ", str(v if v is not None else "").replace("\x00", "")).strip()[:limit]


# ---------------------------------------------------------------- sheets
def _sheets(data: bytes, filename: str) -> dict[str, list[tuple]]:
    """Sheet title -> rows. Values only: formulas and macros are never run."""
    if len(data) > MAX_BYTES:
        raise ImportProblem([("The file is larger than 15 MB.", "El archivo pesa más de 15 MB.")])
    bad = ImportProblem([("The file could not be read. Save it as .xlsx or .csv and try again.",
                          "No se pudo leer el archivo. Guárdalo como .xlsx o .csv e inténtalo de nuevo.")])
    if filename.lower().endswith(".csv"):
        try:
            body = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            body = data.decode("cp1252", errors="replace")
        head = body.strip().splitlines()[0] if body.strip() else ""
        try:
            return {"sales": list(csv.reader(io.StringIO(body), delimiter=max(";,\t", key=head.count)))}
        except csv.Error as e:
            raise bad from e
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            if sum(i.file_size for i in z.infolist()) > MAX_UNZIPPED:      # a tiny file that unpacks into gigabytes
                raise bad
        wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        return {ws.title: list(ws.iter_rows(values_only=True, max_row=MAX_ROWS + 20, max_col=40)) for ws in wb.worksheets[:12]}
    except ImportProblem:
        raise
    except Exception as e:
        raise bad from e


def _table(rows: list, fields: dict[str, str], need: tuple[str, ...]) -> list[tuple[int, dict]] | None:
    """Finds the header row among the first 10 and returns [(row number in Excel, {field: value})]."""
    names = {a: f for f, aliases in fields.items() for a in aliases.split("|")}
    for h, row in enumerate(rows[:10]):
        cols: dict[str, int] = {}
        for j, cell in enumerate(row):
            f = names.get(re.sub(r" (cop|usd|mxn|eur|en pesos)$", "", plain(cell))) if cell is not None else None
            if f and f not in cols:
                cols[f] = j
        if all(any(n in cols for n in group.split("|")) for group in need):
            out = []
            for i, r in enumerate(rows[h + 1:], h + 2):
                rec = {f: r[j] if j < len(r) else None for f, j in cols.items()}
                if any(text(v) for v in rec.values()):
                    out.append((i, rec))
            return out
    return None


class _Check:
    """Collects problems, and stops writing them down when there are plenty."""

    def __init__(self):
        self.problems: list[tuple[str, str]] = []
        self.count = 0

    def add(self, en: str, es: str) -> None:
        self.count += 1
        if len(self.problems) < MAX_ERRORS:
            self.problems.append((en, es))

    def stop(self) -> None:
        if self.problems:
            more = self.count - len(self.problems)
            raise ImportProblem(self.problems + ([(f"…and {more} more.", f"…y {more} más.")] if more else []))


NEED = ("date", "product|sku", "qty", "total", "cost")


class _Reader:
    """Builds the company sheet by sheet. Products exist only if they have sales; suppliers and sites can come from any sheet."""

    def __init__(self, sheets: dict[str, list]):
        self.sheets = {}
        for title, rows in sheets.items():
            kind = next((k for k, names in SHEETS.items() if plain(title) in names.split("|")), None)
            if kind:
                self.sheets.setdefault(kind, rows)
        if "sales" not in self.sheets:      # a workbook with its own names: take the first sheet that looks like sales
            self.sheets["sales"] = next((r for r in sheets.values() if _table(r, SALES, NEED)), next(iter(sheets.values()), []))
        self.ck, self.notes = _Check(), []
        self.products: dict[str, dict] = {}
        self.by_name: dict[str, str] = {}
        self.sites: dict[str, str] = {}
        self.suppliers: dict[str, dict] = {}
        self.sales: dict[tuple, list] = defaultdict(lambda: [0.0, 0.0])
        self.stock: dict[tuple, float] = {}
        self.orders: dict[str, dict] = {}

    def supplier(self, name) -> str:
        k = plain(text(name))
        self.suppliers.setdefault(k, {"name": text(name) or "Sin proveedor"})
        return k

    def site(self, name, infer: bool = False) -> str:
        if infer and not text(name) and len(self.sites) == 1:
            return next(iter(self.sites))
        name = text(name, 40) or "Principal"
        k = plain(name) or name.lower()
        self.sites.setdefault(k, name)
        return k

    def product(self, rec) -> str | None:
        code = text(rec.get("sku"), 40).upper()
        return (code if code in self.products else None) if code else self.by_name.get(plain(text(rec.get("product"))))

    def rows(self, kind: str, fields: dict, need: tuple, en: str, es: str) -> list[tuple[int, dict]]:
        rows = self.sheets.get(kind)
        t = _table(rows, fields, need) if rows else []
        if t is None:
            if any(any(text(v) for v in r) for r in rows):
                self.notes.append((f"The {en} sheet was not used: its columns were not recognized.",
                                   f"La hoja {es} no se usó: no se reconocieron sus columnas."))
            return []
        return t

    # ------------------------------------------------------------ one method per sheet
    def read_sales(self) -> None:
        ck = self.ck
        rows = _table(self.sheets["sales"], SALES, NEED)
        if rows is None:
            raise ImportProblem([(
                "The sales sheet needs these columns: Date, Product, Quantity, Total sale and Unit cost. Use the template as a guide.",
                "La hoja de ventas necesita estas columnas: Fecha, Producto, Cantidad, Venta total y Costo unitario. Guíate con la plantilla.")])
        if len(rows) > MAX_ROWS:
            raise ImportProblem([("There are more than 200,000 sales rows.", "Hay más de 200.000 filas de ventas.")])
        if not rows:
            ck.add("The sales sheet has no rows.", "La hoja de ventas no tiene filas.")
        latest = date.today() + timedelta(days=1)
        costs: dict[str, list] = defaultdict(lambda: [0.0, 0.0])
        without: dict[str, int] = {}
        for n, r in rows:
            raw = {f: text(r.get(f), 30) for f in ("date", "qty", "total", "cost")}
            d, qty, total, cost = to_date(r.get("date")), to_number(r.get("qty")), to_number(r.get("total")), to_number(r.get("cost"))
            code, name = text(r.get("sku"), 40).upper(), text(r.get("product"))
            if d is None or d.year < 2000 or d > latest:
                ck.add(f"Sales, row {n}: the date «{raw['date']}» is not valid. Write it as 31/12/2025, not in the future.",
                       f"Ventas, fila {n}: la fecha «{raw['date']}» no es válida. Escríbela como 31/12/2025, sin fechas futuras.")
            if not code and not plain(name):
                ck.add(f"Sales, row {n}: the product is missing.", f"Ventas, fila {n}: falta el producto.")
            if qty is None:
                ck.add(f"Sales, row {n}: the quantity «{raw['qty']}» is not a number.", f"Ventas, fila {n}: la cantidad «{raw['qty']}» no es un número.")
            if total is None:
                ck.add(f"Sales, row {n}: the total sale «{raw['total']}» is not a number.", f"Ventas, fila {n}: la venta total «{raw['total']}» no es un número.")
            if (cost is None and raw["cost"]) or (cost is not None and cost < 0):
                ck.add(f"Sales, row {n}: the unit cost «{raw['cost']}» is not valid.", f"Ventas, fila {n}: el costo unitario «{raw['cost']}» no es válido.")
            if abs(qty or 0) >= 1e10 or abs(total or 0) >= 1e13 or (cost or 0) >= 1e9:
                ck.add(f"Sales, row {n}: a figure is too large.", f"Ventas, fila {n}: hay una cifra demasiado grande.")
            if ck.count:
                continue
            key = code or self.by_name.get(plain(name)) or f"P{len(self.products) + 1:04d}"
            p = self.products.setdefault(key, {"sku": key, "name": name or code, "category": "", "supplier": ""})
            if name:
                self.by_name.setdefault(plain(name), key)
            p["category"] = p["category"] or text(r.get("category"), 60)
            p["supplier"] = p["supplier"] or text(r.get("supplier"))
            s = self.sales[(d, self.site(r.get("site")), key)]
            s[0] += qty
            s[1] += total
            if cost is None:
                without.setdefault(key, n)
            elif qty > 0:
                costs[key][0] += cost * qty
                costs[key][1] += qty
            else:
                costs[key]          # a return still tells that the product has a known cost
                self.products[key].setdefault("last_cost", cost)
        for key, n in without.items():
            if key not in costs:
                name = self.products[key]["name"]
                ck.add(f"Sales, row {n}: «{name}» has no unit cost in any row, so its profit cannot be known.",
                       f"Ventas, fila {n}: «{name}» no tiene costo unitario en ninguna fila, así que no se puede saber su ganancia.")
        if len(self.products) > MAX_PRODUCTS:
            ck.add(f"There are more than {MAX_PRODUCTS} different products.", f"Hay más de {MAX_PRODUCTS} productos distintos.")
        ck.stop()
        if not any(p["category"] for p in self.products.values()):
            self.notes.append(("There were no categories: everything is under «General».", "No había categorías: todo quedó en «General»."))
        if not any(p["supplier"] for p in self.products.values()):
            self.notes.append(("There were no suppliers: everything is under «Sin proveedor».", "No había proveedores: todo quedó en «Sin proveedor»."))
        for k, p in self.products.items():
            p["cost"] = round(costs[k][0] / costs[k][1], 4) if costs[k][1] else p.get("last_cost", 0.0)
            p["category"] = p["category"] or "General"
            p["supplier"] = self.supplier(p["supplier"])

    def read_suppliers(self) -> None:
        seen: dict[str, int] = {}
        for n, r in self.rows("suppliers", SUPPLIERS, ("supplier",), "Suppliers", "Proveedores"):
            if not text(r.get("supplier")):
                continue
            s = self.suppliers[self.supplier(r["supplier"])]
            for f, en, es in (("lead", "delivery days", "días de entrega"), ("terms", "payment days", "días de pago")):
                v = to_number(r.get(f))
                if text(r.get(f)) and (v is None or not 0 <= v <= 365):
                    self.ck.add(f"Suppliers, row {n}: the {en} must be between 0 and 365.",
                                f"Proveedores, fila {n}: los {es} deben estar entre 0 y 365.")
                elif v is not None:
                    s[f] = int(v)
            tax = text(r.get("tax_id"), 30)
            if tax and tax in seen:
                self.ck.add(f"Suppliers, row {n}: the tax id {tax} is repeated (row {seen[tax]}).",
                            f"Proveedores, fila {n}: el NIT {tax} está repetido (fila {seen[tax]}).")
            elif tax:
                seen[tax] = n
                s["tax_id"] = tax

    def read_stock(self) -> None:
        skipped = 0
        for n, r in self.rows("stock", STOCK, ("product|sku", "on_hand"), "Inventory", "Inventario"):
            key, q = self.product(r), to_number(r.get("on_hand"))
            if q is None or not 0 <= q < 1e10:
                self.ck.add(f"Inventory, row {n}: the stock «{text(r.get('on_hand'), 30)}» is not valid.",
                            f"Inventario, fila {n}: las existencias «{text(r.get('on_hand'), 30)}» no son válidas.")
            elif key is None:
                skipped += 1
            else:
                k = (self.site(r.get("site"), infer=True), key)
                self.stock[k] = self.stock.get(k, 0.0) + q
        self.skipped(skipped, "inventory", "inventario")
        if not self.stock:
            self.notes.append(("Without inventory, stock counts as zero and the purchase plan covers all the demand.",
                               "Sin inventario, las existencias cuentan como cero y el plan de compras cubre toda la demanda."))

    def read_orders(self) -> None:
        skipped = 0
        for n, r in self.rows("orders", ORDERS, ("po", "supplier", "date", "product|sku", "qty", "price"), "Orders", "Órdenes"):
            po, d, sup = text(r.get("po"), 40), to_date(r.get("date")), text(r.get("supplier"))
            qty, price = to_number(r.get("qty")), to_number(r.get("price"))
            got, got_on = to_number(r.get("received")), to_date(r.get("received_on"))
            if (not po or d is None or not sup or not qty or not 0 < qty < 1e10 or price is None or not 0 <= price < 1e9
                    or not 0 <= (got or 0) < 1e10 or (got_on and got_on < d)):
                self.ck.add(f"Orders, row {n}: check the number, supplier, dates, quantities and price.",
                            f"Órdenes, fila {n}: revisa el número, el proveedor, las fechas, las cantidades y el precio.")
                continue
            key = self.product(r)
            if key is None:
                skipped += 1
                continue
            o = self.orders.setdefault(po, {"supplier": self.supplier(sup), "site": self.site(r.get("site"), infer=True),
                                            "date": d, "lines": {}, "received_on": None})
            if o["supplier"] != plain(sup):
                self.ck.add(f"Orders, row {n}: order {po} already belongs to another supplier.",
                            f"Órdenes, fila {n}: la orden {po} ya es de otro proveedor.")
                continue
            ln = o["lines"].setdefault(key, {"qty": 0.0, "price": price, "received": 0.0})
            ln["qty"] += qty
            if got:
                ln["received"] += got
                o["received_on"] = max(x for x in (o["received_on"], got_on or d) if x)
        self.skipped(skipped, "order", "órdenes")

    def skipped(self, n: int, en: str, es: str) -> None:
        if n:
            self.notes.append((f"{n} {en} rows were skipped because those products have no sales.",
                               f"Se omitieron {n} filas de {es} porque esos productos no tienen ventas."))


def read(data: bytes, filename: str) -> dict:
    """The workbook as clean records. Raises ImportProblem with everything there is to fix."""
    r = _Reader(_sheets(data, filename))
    r.read_sales()
    r.read_suppliers()
    r.read_stock()
    r.read_orders()
    if len(r.sites) > MAX_SITES:
        r.ck.add(f"There are more than {MAX_SITES} sites. Check the Site column.", f"Hay más de {MAX_SITES} sedes. Revisa la columna Sede.")
    r.ck.stop()
    if any("lead" not in s for s in r.suppliers.values()):
        r.notes.append((f"Suppliers without delivery days were given {LEAD_DAYS} days.",
                        f"A los proveedores sin días de entrega se les asumieron {LEAD_DAYS} días."))
    return {"products": r.products, "sites": r.sites, "suppliers": r.suppliers, "sales": dict(r.sales), "stock": r.stock,
            "orders": r.orders, "notes": r.notes}

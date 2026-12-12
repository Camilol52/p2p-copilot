"""Computes each report as plain data: KPIs, charts, tables and notes, already in the reader's language.

Screen, PDF and Excel all render this same structure, so a figure can never differ between them. Everything here is
SQL and arithmetic. No language model takes part, so the same choices always give the same report.
"""
from __future__ import annotations

from datetime import date, timedelta

import pandas as pd

from p2p.analytics.forecast import reorder_suggestions
from p2p import workspace
from p2p.analytics.kpis import slow_movers
from p2p.db.conn import read_df

KINDS = ("executive", "profit", "spend", "invoices", "suppliers", "stock")
CATEGORIES_ES = {
    "Ceramics": "Cerámica", "Home Decor": "Decoración", "Bags": "Bolsos", "Kitchen & Baking": "Cocina y repostería",
    "Paper & Party": "Papelería y fiesta", "Lighting & Candles": "Iluminación y velas", "Textiles": "Textiles",
    "Toys & Games": "Juguetes y juegos"}
EXC = {
    "duplicate_invoice": ("Duplicate invoice", "Factura duplicada"), "tax_error": ("Tax error", "Error de impuestos"),
    "qty_over_received": ("Billed more than received", "Cobrado más de lo recibido"),
    "price_over_contract": ("Price over contract", "Precio mayor al contrato"),
    "arithmetic_error": ("Arithmetic error", "Error de cálculo"),
    "unknown_item": ("Item not on the order", "Artículo fuera de la orden"),
    "missing_po": ("No purchase order", "Sin orden de compra"),
    "no_goods_receipt": ("No goods receipt", "Sin recibo de mercancía"),
    "unknown_supplier": ("Unknown supplier", "Proveedor desconocido"),
    "po_supplier_mismatch": ("Order of another supplier", "Orden de otro proveedor"),
    "currency_mismatch": ("Currency mismatch", "Moneda distinta")}
MONTHS = {"en": "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(),
          "es": "ene feb mar abr may jun jul ago sep oct nov dic".split()}
LONG_MONTHS = {"en": "January February March April May June July August September October November December".split(),
               "es": "enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre".split()}


# ---------------------------------------------------------------- small helpers
def number(v, lang: str, digits: int = 0) -> str:
    s = f"{v:,.{digits}f}"
    return s.translate(str.maketrans(",.", ".,")) if lang == "es" else s


def fmt(v, kind: str, lang: str) -> str:
    """kind: usd | int | pct | text"""
    if v is None or (kind != "text" and pd.isna(v)):
        return "n/a" if kind != "text" else ""
    if kind == "text":
        return str(v)
    if kind == "usd":
        return f"{workspace.money()} {number(v, lang)}"
    if kind == "pct":
        return number(v * 100, lang, 1) + (" %" if lang == "es" else "%")
    return number(v, lang)


def day(d, lang: str) -> str:
    d = pd.Timestamp(d)
    m = MONTHS[lang][d.month - 1]
    return f"{d.day} {m} {d.year}" if lang == "es" else f"{m} {d.day}, {d.year}"


def _f(v) -> float:
    return 0.0 if v is None or pd.isna(v) else float(v)


def _grain(start: date, end: date) -> str:
    days = (end - start).days + 1
    return "day" if days <= 16 else "week" if days <= 75 else "month"


def _series(df: pd.DataFrame, start: date, end: date, grain: str, lang: str, col: str) -> list[dict]:
    """One point per period, including the empty ones, so a month without sales is seen as zero and not skipped."""
    have = {pd.Timestamp(p).date(): _f(v) for p, v in zip(df["period"], df[col])}
    d = {"day": start, "week": start - timedelta(days=start.weekday()), "month": start.replace(day=1)}[grain]
    out = []
    while d <= end:
        m = MONTHS[lang][d.month - 1]
        if grain == "month":
            label = f"{m} {d.year % 100:02d}" if start.year != end.year else m
        else:
            label = f"{d.day} {m}" if lang == "es" else f"{m} {d.day}"
        out.append({"label": label, "value": round(have.get(d, 0.0), 2)})
        d = (d + timedelta(days=32)).replace(day=1) if grain == "month" else d + timedelta(days=1 if grain == "day" else 7)
    return out


def _year_before(d: date) -> date:
    return d.replace(year=d.year - 1, day=28) if (d.month, d.day) == (2, 29) else d.replace(year=d.year - 1)


def _coverage(table: str, col: str) -> tuple[date, date] | None:
    r = read_df(f"select min({col}) a, max({col}) b from {table}").iloc[0]
    if pd.isna(r.a):
        return None
    return pd.Timestamp(r.a).date(), pd.Timestamp(r.b).date()


# ---------------------------------------------------------------- queries
_SALES = """
    from sales sa join sites si using (site_id) join products p using (product_id)
    join fx_rates fs on fs.currency = si.currency
    join contracts ct on ct.supplier_id = p.supplier_id
    join contract_prices cp on cp.contract_id = ct.contract_id and cp.product_id = p.product_id
    join fx_rates fc on fc.currency = ct.currency
    where sa.sale_date between cast(:a as date) and cast(:b as date)
      and (cast(:site as text) is null or si.code = cast(:site as text))
      and (cast(:cat as text) is null or p.category = cast(:cat as text))"""
_MONEY = """sum(sa.revenue * fs.rate_to_usd)::float revenue, sum(sa.qty * cp.agreed_price * fc.rate_to_usd)::float cost,
            sum(sa.qty)::float units"""
_NOT_DUP = "and i.invoice_id not in (select invoice_id from match_exceptions where type = 'duplicate_invoice')"
_USD = "sum(i.subtotal * fx.rate_to_usd)::float usd, count(*) n"


def _sales(select: str, tail: str, a: date, b: date, site, cat) -> pd.DataFrame:
    df = read_df(f"select {select} {_SALES} {tail}", {"a": a.isoformat(), "b": b.isoformat(), "site": site, "cat": cat})
    df["profit"] = df["revenue"].astype(float) - df["cost"].astype(float)
    return df


def _invoices(select: str, where: str, tail: str, a: date, b: date, site, sup, join: str = "") -> pd.DataFrame:
    return read_df(f"""
        select {select} from invoices i join suppliers s using (supplier_id) join fx_rates fx on fx.currency = i.currency
        {join} left join purchase_orders po on po.po_number = i.po_number left join sites si on si.site_id = po.site_id
        where i.issue_date between cast(:a as date) and cast(:b as date)
          and (cast(:sup as text) is null or s.code = cast(:sup as text))
          and (cast(:site as text) is null or si.code = cast(:site as text)) {where} {tail}""",
                   {"a": a.isoformat(), "b": b.isoformat(), "site": site, "sup": sup})


_SCORES = """
    with d as (select po.supplier_id, count(*) n, avg(((gr.received_date - po.order_date) <= s.lead_time_days)::int)::float on_time,
                      avg(gr.received_date - po.order_date)::float days
               from purchase_orders po join goods_receipts gr using (po_id) join suppliers s using (supplier_id)
               where gr.received_date between cast(:a as date) and cast(:b as date) group by 1),
    f as (select po.supplier_id, (sum(gl.qty_received) / nullif(sum(pl.qty), 0))::float fill from goods_receipts gr
          join gr_lines gl using (gr_id) join po_lines pl using (po_line_id) join purchase_orders po on po.po_id = gr.po_id
          where gr.received_date between cast(:a as date) and cast(:b as date) group by 1),
    v as (select i.supplier_id, count(*) n,
                 avg((not exists (select 1 from match_exceptions e where e.invoice_id = i.invoice_id))::int)::float clean
          from invoices i where i.issue_date between cast(:a as date) and cast(:b as date) group by 1)
    select s.name sname, s.lead_time_days promised, d.n::float deliveries, d.on_time, d.days, f.fill, v.n::float invoices, v.clean
    from suppliers s left join d using (supplier_id) left join f using (supplier_id) left join v using (supplier_id)
    where (cast(:sup as text) is null or s.code = cast(:sup as text))"""


class _Report:
    """Collects the pieces of one report in one language."""

    def __init__(self, start: date, end: date, lang: str, site, supplier, category):
        self.start, self.end, self.lang = start, end, lang
        self.site, self.supplier, self.category = site, supplier, category
        self.kpis, self.charts, self.tables, self.notes = [], [], [], []
        self.headline, self.empty = "", False
        self.grain = _grain(start, end)

    def _(self, en: str, es: str) -> str:
        return es if self.lang == "es" else en

    def fmt(self, v, kind: str) -> str:
        return fmt(v, kind, self.lang)

    def cat(self, c: str) -> str:
        return CATEGORIES_ES.get(c, c) if self.lang == "es" else c

    def exc(self, t: str) -> str:
        return EXC.get(t, (t, t))[self.lang == "es"]

    def kpi(self, label, value, kind, before=None, points=False):
        delta = None
        if value is not None and before:
            ch = value - before if points else (value - before) / abs(before)
            unit = self._(" pts", " puntos") if points else self._("%", " %")
            delta = {"text": ("" if round(abs(ch), 3) == 0 else "+" if ch >= 0 else "-") + number(abs(ch) * 100, self.lang, 1) + unit, "good": bool(ch >= 0 or round(abs(ch), 3) == 0)}
        self.kpis.append({"label": label, "value": value, "kind": kind, "text": self.fmt(value, kind), "delta": delta})

    def chart(self, type_, title, data, unit="usd"):
        if data:
            self.charts.append({"type": type_, "title": title, "unit": unit, "data": data})

    def table(self, title, cols, rows, total=None):
        if not rows:
            return
        txt = lambda r: [self.fmt(v, cols[j][1]) for j, v in enumerate(r)]  # noqa: E731
        self.tables.append({"title": title, "columns": [{"label": a, "kind": k} for a, k in cols], "rows": rows, "total": total,
                            "text": [txt(r) for r in rows], "total_text": txt(total) if total else None})

    def by(self) -> str:
        return {"day": self._("by day", "por día"), "week": self._("by week", "por semana"), "month": self._("by month", "por mes")}[self.grain]

    def coverage(self, table: str, col: str, what: str) -> tuple[date, date]:
        span = _coverage(table, col)
        if span is None:
            self.notes.append(self._(f"There are no {what.lower()} on record yet.", f"Aún no hay {what.lower()} registradas."))
            return self.start, self.end
        a, b = span
        if self.start < a or self.end > b:
            self.notes.append(self._(f"{what} on record run from {day(a, 'en')} to {day(b, 'en')}; days outside that range count as zero.",
                                     f"{what} registradas: del {day(a, 'es')} al {day(b, 'es')}. Los días fuera de ese rango cuentan como cero."))
        return a, b


def _profit(r: _Report, full: bool) -> None:
    _, f = r._, r.fmt
    where = (r.start, r.end, r.site, r.category)
    s0, s1 = r.coverage("sales", "sale_date", _("Sales", "Ventas"))
    tot = _sales(_MONEY, "", *where).iloc[0]
    rev, cost, profit = _f(tot.revenue), _f(tot.cost), _f(tot.profit)
    margin = profit / rev if rev else None
    cap, prev = min(r.end, s1), None
    if r.start <= cap and _year_before(r.start) >= s0:
        a, b = _year_before(r.start), _year_before(cap)
        p = _sales(_MONEY, "", a, b, r.site, r.category).iloc[0]
        if _f(p.revenue):
            prev = p
            r.notes.append(_(f"Changes compare with the same dates one year earlier ({day(a, 'en')} to {day(b, 'en')}).",
                             f"Las variaciones comparan con las mismas fechas del año anterior ({day(a, 'es')} a {day(b, 'es')})."))
    if workspace.active() == "own":
        r.notes.append(_("Gross profit is sales minus the cost of what was sold. It uses the average cost of each product for every date and does not subtract rent, payroll or taxes.",
                         "La ganancia bruta es ventas menos el costo de lo vendido. Usa el costo promedio de cada producto para todas las fechas y no descuenta arriendo, nómina ni impuestos."))
    else:
        r.notes.append(_("Gross profit is sales minus the contract cost of what was sold. It uses today's contract prices for every date and does not subtract rent, payroll or taxes.",
                         "La ganancia bruta es ventas menos el costo pactado de lo vendido. Usa los precios de contrato actuales para todas las fechas y no descuenta arriendo, nómina ni impuestos."))

    def old(col):
        return None if prev is None else _f(prev[col])

    r.kpi(_("Sales", "Ventas"), rev, "usd", old("revenue"))
    r.kpi(_("Gross profit", "Ganancia bruta"), profit, "usd", old("profit"))
    r.kpi(_("Gross margin", "Margen bruto"), margin, "pct", None if prev is None else old("profit") / old("revenue"), points=True)
    r.empty = rev == 0
    if r.empty:
        return
    t = _sales(f"date_trunc('{r.grain}', sa.sale_date) period, {_MONEY}", "group by 1", *where)
    pts = _series(t, r.start, r.end, r.grain, r.lang, "profit")
    r.chart("area", f"{_('Gross profit', 'Ganancia bruta')} {r.by()} (USD)", pts)
    r.headline = _(f"Gross profit was {f(profit, 'usd')} on sales of {f(rev, 'usd')}, a margin of {f(margin, 'pct')}.",
                   f"La ganancia bruta fue de {f(profit, 'usd')} sobre ventas de {f(rev, 'usd')}: un margen de {f(margin, 'pct')}.")
    if not full:
        return
    if len(pts) > 1:
        best = max(pts, key=lambda x: x["value"])
        if r.grain == "month":
            short, *year = best["label"].split()
            best = {**best, "label": " ".join([LONG_MONTHS[r.lang][MONTHS[r.lang].index(short)], *(["20" + y for y in year] if r.lang == "en" else ["de 20" + y for y in year])])}
        name = {"day": ("day", "El mejor día"), "week": ("week (starting on that day)", "La mejor semana (la que inicia ese día)"), "month": ("month", "El mejor mes")}[r.grain]
        r.headline += _(f" The best {name[0]} was {best['label']}, with {f(best['value'], 'usd')}.", f" {name[1]} fue {best['label']}, con {f(best['value'], 'usd')}.")
    r.kpi(_("Units sold", "Unidades vendidas"), _f(tot.units), "int", old("units"))
    money = [(_("Sales", "Ventas"), "usd"), (_("Cost", "Costo"), "usd"), (_("Gross profit", "Ganancia bruta"), "usd"), (_("Margin", "Margen"), "pct")]
    row = lambda x: [x.revenue, x.cost, x.profit, x.profit / x.revenue if x.revenue else None]  # noqa: E731
    total = ["Total", rev, cost, profit, margin]
    if not r.category:
        g = _sales(f"p.category, {_MONEY}", "group by 1", *where).sort_values("profit", ascending=False)
        r.chart("bar", _("Gross profit by category (USD)", "Ganancia bruta por categoría (USD)"),
                [{"label": r.cat(x.category), "value": round(x.profit, 2)} for x in g.itertuples()])
        r.table(_("By category", "Por categoría"), [(_("Category", "Categoría"), "text"), *money], [[r.cat(x.category), *row(x)] for x in g.itertuples()], total)
    if not r.site:
        g = _sales(f"si.code, {_MONEY}", "group by 1", *where).sort_values("profit", ascending=False)
        r.table(_("By site", "Por sede"), [(_("Site", "Sede"), "text"), *money], [[workspace.site_name(x.code, r.lang), *row(x)] for x in g.itertuples()], total)
    g = _sales(f"p.sku, p.description, {_MONEY}", "group by 1,2", *where).sort_values("profit", ascending=False).head(10)
    r.table(_("The 10 products that earned the most", "Los 10 productos que más ganancia dejaron"),
            [("SKU", "text"), (_("Product", "Producto"), "text"), (_("Units", "Unidades"), "int"), money[0], money[2]],
            [[x.sku, x.description, x.units, x.revenue, x.profit] for x in g.itertuples()])


def _spend(r: _Report, full: bool) -> None:
    _, f = r._, r.fmt
    where = (r.start, r.end, r.site, r.supplier)
    r.coverage("invoices", "issue_date", _("Invoices", "Facturas"))
    if not full and _coverage("invoices", "issue_date") is None:      # nothing to summarize yet: a zero would look like a fact
        return
    sp = _invoices(f"s.name sname, {_USD}", _NOT_DUP, "group by 1 order by 2 desc", *where)
    total, n = float(sp.usd.sum()), int(sp.n.sum())
    r.kpi(_("Purchases", "Compras"), total, "usd")
    r.notes.append(_("Purchases are before tax, converted to USD. Duplicate invoices are left out.", "Las compras van antes de impuestos, convertidas a USD. No incluyen facturas duplicadas."))
    bars = [{"label": x.sname, "value": round(x.usd, 2)} for x in sp.itertuples()]
    title = _("Purchases by supplier (USD)", "Compras por proveedor (USD)")
    if not full:
        if len(bars) > 5:
            title = _("The 5 largest suppliers (USD)", "Los 5 proveedores con más compras (USD)")
        r.chart("bar", title, bars[:5])
        return
    r.empty = n == 0
    r.kpi(_("Invoices", "Facturas"), n, "int")
    r.kpi(_("Average invoice", "Factura promedio"), total / n if n else None, "usd")
    r.kpi(_("Suppliers", "Proveedores"), len(sp), "int")
    if r.empty:
        return
    t = _invoices(f"date_trunc('{r.grain}', i.issue_date) period, {_USD}", _NOT_DUP, "group by 1", *where)
    r.chart("area", f"{_('Purchases', 'Compras')} {r.by()} (USD)", _series(t, r.start, r.end, r.grain, r.lang, "usd"))
    if len(sp) > 1:
        r.chart("bar", title, bars)
    r.table(_("By supplier", "Por proveedor"),
            [(_("Supplier", "Proveedor"), "text"), (_("Invoices", "Facturas"), "int"), (_("Purchases", "Compras"), "usd"), (_("Share", "Parte"), "pct")],
            [[x.sname, int(x.n), x.usd, x.usd / total] for x in sp.itertuples()], ["Total", n, total, 1.0])
    big = _invoices("i.invoice_number, s.name sname, i.issue_date, i.po_number, (i.subtotal * fx.rate_to_usd)::float usd", _NOT_DUP, "order by usd desc limit 10", *where)
    r.table(_("The 10 largest invoices", "Las 10 facturas más grandes"),
            [(_("Invoice", "Factura"), "text"), (_("Supplier", "Proveedor"), "text"), (_("Date", "Fecha"), "text"), (_("Order", "Orden"), "text"), (_("Amount", "Valor"), "usd")],
            [[x.invoice_number, x.sname, day(x.issue_date, r.lang), x.po_number, x.usd] for x in big.itertuples()])
    top = sp.iloc[0]
    r.headline = _(f"{f(total, 'usd')} were purchased in {n} invoices. {top.sname} is the largest supplier, with {f(top.usd / total, 'pct')} of the total.",
                   f"Se compraron {f(total, 'usd')} en {n} facturas. {top.sname} es el mayor proveedor, con {f(top.usd / total, 'pct')} del total.")


def _control(r: _Report, full: bool) -> float:
    _, f = r._, r.fmt
    where = (r.start, r.end, r.site, r.supplier)
    pr = _invoices("i.invoice_id, i.invoice_number, s.name sname, i.issue_date, e.type, e.status, (e.amount_impact * fx.rate_to_usd)::float usd",
                   "", "order by usd desc nulls last", *where, join="join match_exceptions e on e.invoice_id = i.invoice_id")
    still = pr[pr.status == "open"]
    risk, found = float(still.usd.sum()), float(pr.usd.sum())
    problem = [(_("Problem", "Problema"), "text"), (_("Cases", "Casos"), "int"), (_("Amount", "Valor"), "usd")]
    grp = pr.groupby("type").agg(n=("type", "size"), usd=("usd", "sum")).sort_values("usd", ascending=False)
    by_type = [_("Problems found, by type", "Problemas encontrados, por tipo"), problem,
               [[r.exc(t), int(x.n), float(x.usd)] for t, x in grp.iterrows()], ["Total", int(grp.n.sum()), found]]
    if not full:
        r.kpi(_("Money at risk", "Dinero en riesgo"), risk, "usd")
        r.table(*by_type)
        return risk
    r.coverage("invoices", "issue_date", _("Invoices", "Facturas"))
    n_all, bad = int(_invoices("count(*) n", "", "", *where).iloc[0].n), int(pr.invoice_id.nunique())
    r.empty = n_all == 0
    r.kpi(_("Invoices checked", "Facturas revisadas"), n_all, "int")
    r.kpi(_("With problems", "Con problemas"), bad, "int")
    r.kpi(_("Wrong charges found", "Cobros errados detectados"), found, "usd")
    r.kpi(_("Still at risk", "Aún en riesgo"), risk, "usd")
    r.chart("bar", _("Amount by type of problem (USD)", "Valor por tipo de problema (USD)"), [{"label": a, "value": round(c, 2)} for a, _n, c in by_type[2]])
    r.table(*by_type)
    g = pr.groupby("sname").agg(n=("type", "size"), usd=("usd", "sum")).sort_values("usd", ascending=False)
    r.table(_("By supplier", "Por proveedor"), [(_("Supplier", "Proveedor"), "text"), *problem[1:]], [[t, int(x.n), float(x.usd)] for t, x in g.iterrows()])
    r.table(_("Cases to review first", "Casos por revisar primero"),
            [(_("Invoice", "Factura"), "text"), (_("Supplier", "Proveedor"), "text"), (_("Date", "Fecha"), "text"), problem[0], problem[2]],
            [[x.invoice_number, x.sname, day(x.issue_date, r.lang), r.exc(x.type), None if pd.isna(x.usd) else x.usd] for x in still.head(20).itertuples()])
    r.notes.append(_("A duplicate puts its full amount at risk. For the other problems, only the difference counts.",
                     "Una factura duplicada arriesga todo su valor. En los demás problemas solo cuenta la diferencia."))
    r.headline = _(f"{bad} of {n_all} invoices had a problem. The checks found {f(found, 'usd')} in wrong charges, and {f(risk, 'usd')} still wait for a decision.",
                   f"{bad} de {n_all} facturas tenían algún problema. Los controles detectaron {f(found, 'usd')} en cobros errados y {f(risk, 'usd')} siguen esperando una decisión.")
    return risk


def _suppliers(r: _Report) -> None:
    _, f = r._, r.fmt
    r.coverage("invoices", "issue_date", _("Invoices", "Facturas"))
    df = read_df(_SCORES, {"a": r.start.isoformat(), "b": r.end.isoformat(), "sup": r.supplier})
    df = df[df.deliveries.notna() | df.invoices.notna()].copy()
    r.empty = df.empty
    if r.empty:
        return
    for c in ("on_time", "fill", "clean", "deliveries", "invoices", "days"):
        df[c] = pd.to_numeric(df[c])
    df["score"] = df[["on_time", "fill", "clean"]].mean(axis=1)
    df = df.sort_values("score")
    avg = lambda c, w: float((df[c].fillna(0) * df[w].fillna(0)).sum() / df[w].sum()) if df[w].sum() else None  # noqa: E731
    r.kpi(_("Deliveries", "Entregas"), int(df.deliveries.sum()), "int")
    r.kpi(_("On time", "A tiempo"), avg("on_time", "deliveries"), "pct")
    r.kpi(_("Error-free invoices", "Facturas sin errores"), avg("clean", "invoices"), "pct")
    r.kpi(_("Suppliers", "Proveedores"), len(df), "int")
    o = df[df.on_time.notna()].sort_values("on_time")
    r.chart("bar", _("On-time deliveries, worst first", "Entregas a tiempo, de peor a mejor"), [{"label": x.sname, "value": round(x.on_time, 4)} for x in o.itertuples()], "pct")
    days = lambda x: f"{'n/a' if pd.isna(x.days) else number(x.days, r.lang, 1)} ({x.promised})"  # noqa: E731
    none = lambda v: None if pd.isna(v) else v  # noqa: E731
    r.table(_("Scorecard, from worst to best", "Calificación, de peor a mejor"),
            [(_("Supplier", "Proveedor"), "text"), (_("Deliveries", "Entregas"), "int"), (_("On time", "A tiempo"), "pct"), (_("Days (agreed)", "Días (pactados)"), "text"),
             (_("Complete", "Completo"), "pct"), (_("Error-free invoices", "Facturas sin errores"), "pct"), (_("Average", "Promedio"), "pct")],
            [[x.sname, none(x.deliveries), none(x.on_time), days(x), none(x.fill), none(x.clean), x.score] for x in df.itertuples()])
    r.notes.append(_("On time: received within the days agreed in the contract. Complete: units received out of units ordered. Average: plain mean of the three percentages.",
                     "A tiempo: recibido dentro de los días pactados en el contrato. Completo: unidades recibidas frente a las pedidas. Promedio: media simple de los tres porcentajes."))
    if len(o):
        w, b = o.iloc[0], o.iloc[-1]
        r.headline = _(f"{w.sname} is the least punctual supplier, with {f(w.on_time, 'pct')} of deliveries on time." if len(o) > 1 else f"{w.sname} delivered on time {f(w.on_time, 'pct')} of the time.",
                       f"{w.sname} es el proveedor menos puntual, con {f(w.on_time, 'pct')} de entregas a tiempo." if len(o) > 1 else f"{w.sname} entregó a tiempo el {f(w.on_time, 'pct')} de las veces.")
        if len(o) > 1:
            r.headline += _(f" The most punctual is {b.sname}, with {f(b.on_time, 'pct')}.", f" El más puntual es {b.sname}, con {f(b.on_time, 'pct')}.")


def _stock(r: _Report, full: bool) -> None:
    """A picture of today: dates do not apply."""
    _, f = r._, r.fmt
    st = reorder_suggestions(r.site)
    risk = int(st.stockout_risk.sum())
    if not full:
        r.kpi(_("Items that may run out (today)", "Artículos por agotarse (hoy)"), risk, "int")
        if risk and workspace.active() == "own":
            r.headline += _(f" {risk} items may run out before a new delivery arrives." if risk > 1 else " One item may run out before a new delivery arrives.",
                            f" {risk} artículos pueden agotarse antes de que llegue un pedido nuevo." if risk > 1 else " Un artículo puede agotarse antes de que llegue un pedido nuevo.")
        return
    if r.supplier:
        st = st[st.supplier == r.supplier]
        risk = int(st.stockout_risk.sum())
    fx = read_df("select currency, rate_to_usd::float r from fx_rates").set_index("currency").r.to_dict()
    st = st.assign(usd=st.amount * st.currency.map(fx))
    buy = st[st.suggested_qty > 0].sort_values("usd", ascending=False)
    slow = slow_movers()
    slow = slow[(slow.site == r.site) if r.site else slow.site.notna()]
    slow = slow[slow.sku.isin(st.sku)]
    cost = float(buy.usd.sum())
    coming = int((st.stockout_risk & (st.suggested_qty == 0)).sum())  # low today, but enough is already ordered
    r.kpi(_("May run out", "Pueden agotarse"), risk, "int")
    r.kpi(_("Items to buy", "Artículos por comprar"), len(buy), "int")
    r.kpi(_("Cost of buying them", "Costo de comprarlos"), cost, "usd")
    r.kpi(_("Money in slow stock", "Dinero en inventario lento"), float(slow.stock_value_usd.sum()), "usd")
    g = buy.groupby("supplier_name").usd.sum().sort_values(ascending=False)
    r.chart("bar", _("Suggested purchases by supplier (USD)", "Compras sugeridas por proveedor (USD)"), [{"label": k, "value": round(float(v), 2)} for k, v in g.items()])
    item = [("SKU", "text"), (_("Product", "Producto"), "text"), (_("Site", "Sede"), "text"), (_("On hand", "En bodega"), "int")]
    r.table(_("What to buy", "Qué comprar"), [*item, (_("Buy", "Comprar"), "int"), (_("Cost", "Costo"), "usd"), (_("May run out", "Puede agotarse"), "text")],
            [[x.sku, x.description, x.site, x.on_hand, x.suggested_qty, x.usd, _("Yes", "Sí") if x.stockout_risk else "No"] for x in buy.head(40).itertuples()])
    r.table(_("Stock that barely moves", "Inventario que casi no se mueve"), [*item, (_("Value", "Valor"), "usd")],
            [[x.sku, x.description, x.site, x.on_hand, x.stock_value_usd] for x in slow.head(15).itertuples()])
    r.notes.append(_(f"This is a picture of the stock on {day(workspace.today(), 'en')}; it does not depend on dates. Slow stock takes 12 weeks or more to sell at the current pace.",
                     f"Es una foto del inventario al {day(workspace.today(), 'es')}; no depende de fechas. El inventario lento tarda 12 semanas o más en venderse al ritmo actual."))
    if len(buy) > 40:
        r.notes.append(_(f"The table lists the 40 most expensive items out of {len(buy)}.", f"La tabla muestra los 40 artículos más costosos de {len(buy)}."))
    r.headline = _(f"{risk} items may run out before a new delivery arrives; {coming} of them already have enough on order. Covering demand means buying {len(buy)} items for {f(cost, 'usd')}.",
                   f"{risk} artículos pueden agotarse antes de que llegue un pedido nuevo; {coming} de ellos ya tienen suficiente en camino. Para cubrir la demanda hay que comprar {len(buy)} artículos por {f(cost, 'usd')}.")


def _executive(r: _Report) -> None:
    _, f = r._, r.fmt
    _profit(r, full=False)
    _spend(r, full=False)
    risk = _control(r, full=False) if _coverage("invoices", "issue_date") else 0
    _stock(r, full=False)
    p = read_df("""select count(distinct po_id) n, sum(pl.qty * pl.unit_price * fx.rate_to_usd)::float usd from purchase_orders po
                   join po_lines pl using (po_id) join fx_rates fx on fx.currency = po.currency join sites si using (site_id)
                   where po.status = 'draft' and (cast(:s as text) is null or si.code = cast(:s as text))""", {"s": r.site}).iloc[0]
    if risk:
        r.headline += _(f" {f(risk, 'usd')} are at risk in invoices with problems.", f" Hay {f(risk, 'usd')} en riesgo en facturas con problemas.")
    if p.n:
        r.headline += _(f" Today, {int(p.n)} orders worth {f(p.usd, 'usd')} await approval.", f" Hoy, {int(p.n)} órdenes por {f(p.usd, 'usd')} esperan aprobación.")


TITLES = {"executive": ("Executive summary", "Resumen ejecutivo"), "profit": ("Sales and profit", "Ventas y ganancias"), "spend": ("Purchases", "Compras"),
          "invoices": ("Invoice control", "Control de facturas"), "suppliers": ("Supplier scorecard", "Calificación de proveedores"),
          "stock": ("Stock and what to buy", "Inventario y qué comprar")}
# which filters mean something in each report; the others are ignored and never printed as if they applied
FILTERS = {"executive": ("site",), "profit": ("site", "category"), "spend": ("site", "supplier"), "invoices": ("site", "supplier"),
           "suppliers": ("supplier",), "stock": ("site", "supplier")}


def build(kind: str, start: date, end: date, lang: str = "en", site: str | None = None, supplier: str | None = None,
          category: str | None = None) -> dict:
    if kind not in KINDS:
        raise ValueError("unknown report")
    if start > end:
        raise ValueError("the start date is after the end date")
    if (end - start).days > 366 * 5:
        raise ValueError("choose five years or less")
    use = FILTERS[kind]
    site = site if "site" in use else None
    supplier = supplier if "supplier" in use else None
    category = category if "category" in use else None
    r = _Report(start, end, lang, site, supplier, category)
    if kind == "profit":
        _profit(r, full=True)
    elif kind == "spend":
        _spend(r, full=True)
    elif kind == "invoices":
        _control(r, full=True)
    elif kind == "suppliers":
        _suppliers(r)
    elif kind == "stock":
        _stock(r, full=True)
    else:
        _executive(r)
    filters, cur = [], workspace.money()
    if site:
        filters.append(workspace.site_name(site, lang))
    if supplier:
        s = read_df("select name from suppliers where code = :c", {"c": supplier})
        filters.append(s.iloc[0, 0] if len(s) else supplier)
    if category:
        filters.append(r.cat(category))
    if r.empty:
        r.headline = r._("There is no data for these choices. Try other dates or filters.", "No hay datos para esta selección. Prueba con otras fechas o filtros.")
    return {"kind": kind, "lang": lang, "title": TITLES[kind][lang == "es"], "filters": filters, "headline": r.headline, "empty": r.empty,
            "period": day(workspace.today(), lang) if kind == "stock" else f"{day(start, lang)} {r._('to', 'a')} {day(end, lang)}",
            "kpis": r.kpis, "charts": [{**c, "title": c["title"].replace("(USD)", f"({cur})")} for c in r.charts], "tables": r.tables,
            "notes": [n.replace(" USD.", f" {cur}.") for n in r.notes], "currency": cur}


def options() -> dict:
    """What the person can choose from, read from the data."""
    s0 = (_coverage("sales", "sale_date") or (workspace.today(), None))[0]
    return {"suppliers": read_df("select code, name from suppliers order by name").to_dict("records"),
            "categories": list(read_df("select distinct category from products order by 1").category),
            "filters": {k: list(v) for k, v in FILTERS.items()}, "first_day": s0.isoformat(), "today": workspace.today().isoformat()}

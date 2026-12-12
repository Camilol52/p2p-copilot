"""Tools the agent can call. Each tool is a small, typed, tested function: the LLM chooses WHICH tool and WITH
WHAT arguments; the numbers always come from code and SQL, never from the model's memory."""
from __future__ import annotations

import ast
import json
import operator
import re
from datetime import date
from decimal import Decimal
from typing import Any, Callable

import pandas as pd

from p2p import workspace
from p2p.agent.sql_guard import SCHEMA_DOC, UnsafeSQL, validate
from p2p.analytics import kpis
from p2p.analytics.forecast import reorder_suggestions
from p2p.analytics.procurement import draft_purchase_orders
from p2p.db.conn import agent_connection, read_df
from p2p.rag.search import detect_suppliers, search
from p2p.reports.build import _MONEY as SALES_MONEY, _sales as sales_query

MAX_ROWS_TO_MODEL = 25

class ToolError(ValueError):
    pass


def _site(v: str | None) -> str | None:
    if not v:
        return None
    code = workspace.find_site(v)
    if code:
        return code
    raise ToolError(f"unknown site {v!r}; use one of: {workspace.describe_sites()}")


def _supplier(v: str | None) -> str | None:
    """Accepts a supplier code or (part of) its name."""
    if not v:
        return None
    if re.fullmatch(r"SUP-[A-Z]{2}-\d{2,4}", v.strip().upper()):
        return v.strip().upper()
    ids, _ = detect_suppliers(v)
    if not ids:
        df = read_df("select code from suppliers where lower(name) like :n", {"n": f"%{v.strip().lower()}%"})
        if len(df) == 1:
            return df.code[0]
        raise ToolError(f"unknown supplier {v!r}")
    return read_df("select code from suppliers where supplier_id=:i", {"i": ids[0]}).code[0]


def _date(v: str | None, default: str) -> str:
    v = v or default
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", v):
        raise ToolError(f"dates must be YYYY-MM-DD, got {v!r}")
    return v


def _table(df: pd.DataFrame) -> dict:
    total = len(df)
    df = df.head(MAX_ROWS_TO_MODEL)
    for c in df.columns:
        if df[c].dtype == object:
            df[c] = df[c].map(lambda x: float(x) if isinstance(x, Decimal) else
                              (x.isoformat() if hasattr(x, "isoformat") else x))
    return {"rows": json.loads(df.to_json(orient="records", date_format="iso")), "total_rows": total,
            "truncated": total > MAX_ROWS_TO_MODEL}


# ---------------------------------------------------------------- tool implementations
def business_overview() -> dict:
    return kpis.overview()


def spend_by_supplier(start_date: str | None = None, end_date: str | None = None) -> dict:
    return _table(kpis.spend_by_supplier(_date(start_date, workspace.year_start()), _date(end_date, workspace.year_end())))


def invoice_exceptions(supplier: str | None = None, exception_type: str | None = None) -> dict:
    df = kpis.exceptions("open", _supplier(supplier), exception_type)
    return {"summary": _table(kpis.exceptions_summary()) if not supplier and not exception_type else None,
            **_table(df.drop(columns=["supplier_name"]))}


def invoice_details(invoice_number: str) -> dict:
    inv = read_df("""select i.invoice_id, i.invoice_number, s.code supplier, s.name supplier_name, i.po_number,
                     i.issue_date, i.due_date, i.currency, i.subtotal::float, i.tax_total::float, i.total::float,
                     i.status, i.source_format, i.extraction from invoices i left join suppliers s using (supplier_id)
                     where upper(i.invoice_number) = upper(:n) order by i.invoice_id""", {"n": invoice_number.strip()})
    if inv.empty:
        raise ToolError(f"invoice {invoice_number} not found")
    ids = inv.invoice_id.tolist()
    lines = read_df("""select invoice_id, line_no, item_code, description, qty::float, unit_price::float,
                       line_total::float, tax_rate::float from invoice_lines where invoice_id = any(:ids)
                       order by invoice_id, line_no""", {"ids": ids})
    exc = read_df("""select invoice_id, type, severity, expected, actual, amount_impact::float, message
                     from match_exceptions where invoice_id = any(:ids)""", {"ids": ids})
    return {"invoices": _table(inv)["rows"], "lines": _table(lines), "exceptions": _table(exc)["rows"]}


def sales_and_profit(start_date: str | None = None, end_date: str | None = None, site: str | None = None) -> dict:
    """Totals are computed here, never left for the model to add up: that is where it made mistakes."""
    a, b, code = _date(start_date, workspace.year_start()), _date(end_date, workspace.year_end()), _site(site)

    def part(df: pd.DataFrame, keys: list[str]) -> list[dict]:
        df = df.assign(gross_profit_usd=df.profit, gross_margin_pct=(100 * df.profit / df.revenue).round(1))
        df = df.rename(columns={"revenue": "revenue_usd", "cost": "cogs_usd"})
        cols = [*keys, "revenue_usd", "cogs_usd", "gross_profit_usd", "gross_margin_pct"]
        return _table(df[cols].round(2).sort_values("month" if "month" in keys else "gross_profit_usd", ascending="month" in keys))["rows"]

    a_, b_ = date.fromisoformat(a), date.fromisoformat(b)
    total = sales_query(SALES_MONEY, "", a_, b_, code, None)
    if pd.isna(total.revenue[0]):
        have = read_df("select min(sale_date) a, max(sale_date) b from sales").iloc[0]
        raise ToolError(f"no sales in that period; sales run from {have.a} to {have.b}")
    return {"period": f"{a} to {b}", "site": code or "all sites together", "TOTAL": part(total, [])[0],
            "by_category": part(sales_query(f"p.category, {SALES_MONEY}", "group by 1", a_, b_, code, None), ["category"]),
            "by_site": part(sales_query(f"si.code site, {SALES_MONEY}", "group by 1", a_, b_, code, None), ["site"]),
            "by_month": part(sales_query(f"to_char(sa.sale_date, 'YYYY-MM') as month, {SALES_MONEY}", "group by 1", a_, b_, code, None), ["month"])}


def top_products(n: int = 10, start_date: str | None = None, end_date: str | None = None,
                 site: str | None = None) -> dict:
    return _table(kpis.top_products(min(int(n), 25), _date(start_date, workspace.year_start()),
                                    _date(end_date, workspace.today().isoformat()),
                                    _site(site)))


def inventory_health(kind: str = "stockout_risk", site: str | None = None) -> dict:
    if kind == "slow_movers":
        df = kpis.slow_movers()
        if site:
            df = df[df.site == _site(site)]
        return _table(df)
    if kind != "stockout_risk":
        raise ToolError("kind must be 'stockout_risk' or 'slow_movers'")
    df = reorder_suggestions(_site(site))
    df = df[df.stockout_risk].sort_values("weeks_of_cover")
    return _table(df[["site", "sku", "description", "supplier", "on_hand", "on_order", "weeks_of_cover",
                      "suggested_qty"]])


def supplier_performance() -> dict:
    df = kpis.supplier_performance().sort_values("on_time_rate")
    for c in ("on_time_rate", "fill_rate", "invoice_accuracy"):
        df[c.replace("_rate", "") + "_pct"] = (100 * df.pop(c).astype(float)).round(1)
    worst, best = (df[df.on_time_pct == v][["supplier", "name", "on_time_pct"]].to_dict("records")
                   for v in (df.on_time_pct.min(), df.on_time_pct.max()))
    return {"least_punctual": worst, "most_punctual": best, "order": "least punctual first", **_table(df)}


def reorder_plan(site: str | None = None, supplier: str | None = None) -> dict:
    df = reorder_suggestions(_site(site))
    df = df[df.suggested_qty > 0]
    if supplier:
        df = df[df.supplier == _supplier(supplier)]
    by_sup = df.groupby(["supplier", "currency"], as_index=False).agg(lines=("sku", "count"),
                                                                      amount=("amount", "sum"))
    return {"by_supplier": _table(by_sup)["rows"],
            **_table(df[["site", "supplier", "sku", "description", "on_hand", "on_order", "forecast_lt_review",
                         "safety_stock", "suggested_qty", "unit_price", "amount", "currency"]])}


def create_draft_purchase_orders(site: str, supplier: str | None = None) -> dict:
    drafts = draft_purchase_orders(_site(site), _supplier(supplier), created_by="agent")
    if not drafts:
        return {"drafts": [], "note": "No new drafts: nothing to buy, or every item is already in a draft awaiting approval."}
    return {"drafts": drafts, "note": "Drafts only. Each one must be approved in the app by the required approver."}


def contract_terms(supplier: str | None = None) -> dict:
    """Structured terms registered for each supplier contract (exact values from the contract master)."""
    df = read_df("""select s.code supplier, s.name, c.code contract, c.start_date, c.end_date, c.currency,
                    c.payment_terms_days, c.price_tolerance_pct::float, s.lead_time_days, c.file_path
                    from contracts c join suppliers s using (supplier_id)
                    where (cast(:s as text) is null or s.code = cast(:s as text)) order by 1""",
                 {"s": _supplier(supplier)})
    return _table(df)


def search_documents(question: str) -> dict:
    hits = search(question, k=4)
    return {"excerpts": [dict(ref=f"{h['title']} — {h['section']}", text=h["text"][:1500]) for h in hits]}


def run_sql(query: str) -> dict:
    try:
        safe = validate(query)
    except UnsafeSQL as e:
        raise ToolError(f"query rejected: {e}") from e
    with agent_connection() as c:
        rows = c.execute(safe).fetchall()
    return _table(pd.DataFrame(rows))


_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
        ast.Pow: operator.pow, ast.USub: operator.neg, ast.UAdd: operator.pos}


def calculate(expression: str) -> dict:
    """Safe arithmetic (no eval): + - * / ** and parentheses on numbers."""
    def ev(n):
        if isinstance(n, ast.Expression):
            return ev(n.body)
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)):
            return n.value
        if isinstance(n, ast.BinOp) and type(n.op) in _OPS:
            return _OPS[type(n.op)](ev(n.left), ev(n.right))
        if isinstance(n, ast.UnaryOp) and type(n.op) in _OPS:
            return _OPS[type(n.op)](ev(n.operand))
        raise ToolError("only numbers and + - * / ** ( ) are allowed")
    expr = expression.replace(",", "")
    if len(expr) > 200:
        raise ToolError("expression too long")
    return {"expression": expression, "result": round(float(ev(ast.parse(expr, mode="eval"))), 4)}


# ---------------------------------------------------------------- registry + JSON schemas for the model
def _fn(name, desc, props=None, required=None):
    return {"type": "function", "function": {"name": name, "description": desc, "parameters": {
        "type": "object", "properties": props or {}, "required": required or []}}}


S, D = {"type": "string"}, {"type": "string", "description": "YYYY-MM-DD"}
SITE = {"type": "string", "description": "one of: <SITES>. Where it is optional, leave it out unless the person "
        "names a site: without it the result covers every site."}
SUP = {"type": "string", "description": "supplier code (e.g. SUP-CO-01) or name"}

TOOLS: dict[str, tuple[Callable[..., Any], dict]] = {
    "business_overview": (business_overview, _fn(
        "business_overview", "Headline KPIs: invoices, invoices with exceptions, money at risk (USD), spend YTD "
        "(USD), draft and open purchase orders.")),
    "spend_by_supplier": (spend_by_supplier, _fn(
        "spend_by_supplier", "Purchases (invoice subtotal, USD) per supplier in a date range.",
        {"start_date": D, "end_date": D})),
    "invoice_exceptions": (invoice_exceptions, _fn(
        "invoice_exceptions", "Open three-way-match exceptions (overcharges, duplicates, quantities billed but not "
        "received, tax and arithmetic errors) with money at risk.",
        {"supplier": SUP, "exception_type": {"type": "string", "enum": [
            "price_over_contract", "qty_over_received", "duplicate_invoice", "tax_error", "arithmetic_error",
            "unknown_item", "missing_po", "no_goods_receipt"]}})),
    "invoice_details": (invoice_details, _fn(
        "invoice_details", "One invoice by number: header, lines and exceptions.", {"invoice_number": S},
        ["invoice_number"])),
    "sales_and_profit": (sales_and_profit, _fn(
        "sales_and_profit", "How much was sold and earned (cuánto se vendió, cuánto se ganó): revenue, cost, gross profit and "
        "margin in USD for a period: grand TOTAL, by category, by site and by month. One call without site covers all sites.",
        {"start_date": D, "end_date": D, "site": SITE})),
    "top_products": (top_products, _fn(
        "top_products", "Best-selling products by revenue (USD). Leave the dates out unless the person gives a period: without them it covers this year.",
        {"n": {"type": "integer"}, "start_date": D, "end_date": D, "site": SITE})),
    "inventory_health": (inventory_health, _fn(
        "inventory_health", "Products at risk of stockout (cover below supplier lead time) or slow movers "
        "(overstock).", {"kind": {"type": "string", "enum": ["stockout_risk", "slow_movers"], "description":
            "stockout_risk: may run out soon (agotarse, quedarse sin stock). slow_movers: too much stock that barely "
            "sells (exceso, baja rotación)"}, "site": SITE},
        ["kind"])),
    "supplier_performance": (supplier_performance, _fn(
        "supplier_performance", "Per supplier: on-time delivery rate, fill rate and invoice accuracy.")),
    "reorder_plan": (reorder_plan, _fn(
        "reorder_plan", "What to buy now, from the demand forecast, stock, open orders and safety "
        "stock. Read-only.", {"site": SITE, "supplier": SUP}, [])),
    "create_draft_purchase_orders": (create_draft_purchase_orders, _fn(
        "create_draft_purchase_orders", "Create DRAFT purchase orders from the reorder plan. Only when the user "
        "explicitly asks to create/prepare orders. Drafts need human approval.", {"site": SITE, "supplier": SUP},
        ["site"])),
    "contract_terms": (contract_terms, _fn(
        "contract_terms", "Exact registered contract terms per supplier: payment terms (days), invoice price "
        "tolerance (%), lead time (days), validity. Use for these fields; use search_documents for other clauses.",
        {"supplier": SUP})),
    "search_documents": (search_documents, _fn(
        "search_documents", "Search supplier contracts and the procurement policy (payment terms, tolerances, "
        "penalties, prices agreed, approval rules...).", {"question": S}, ["question"])),
    "run_sql": (run_sql, _fn(
        "run_sql", "Read-only SQL for questions no other tool answers. Not for profit: sales has no cost column, "
        "use sales_and_profit. " + SCHEMA_DOC, {"query": S}, ["query"])),
    "calculate": (calculate, _fn(
        "calculate", "Arithmetic on numbers taken from tool results (differences, sums, percentages).",
        {"expression": S}, ["expression"])),
}

# tools the routing step may not pick: one writes (only on an explicit request), the other is no data source
NOT_SOURCES = {"create_draft_purchase_orders", "calculate"}


def schemas() -> list[dict]:
    """Tool descriptions for the model, with the sites of the active company filled in."""
    text = json.dumps([spec for _, spec in TOOLS.values()], ensure_ascii=False)
    return json.loads(text.replace("USD", workspace.money()).replace("<SITES>", json.dumps(workspace.describe_sites(), ensure_ascii=False)[1:-1]))


def call(name: str, args: dict) -> dict:
    if name not in TOOLS:
        raise ToolError(f"unknown tool {name}")
    fn, spec = TOOLS[name]
    allowed = set(spec["function"]["parameters"]["properties"])
    clean = {k: v for k, v in (args or {}).items() if k in allowed and v not in (None, "")}
    missing = [r for r in spec["function"]["parameters"]["required"] if r not in clean]
    if missing:
        raise ToolError(f"missing argument(s): {', '.join(missing)}")
    return _own_currency(fn(**clean))


def _own_currency(x):
    """revenue_usd -> revenue_cop when the company reports in pesos, so the model never reads pesos as dollars."""
    cur = workspace.money().lower()
    if cur == "usd":
        return x
    if isinstance(x, dict):
        return {re.sub(r"_usd\b", f"_{cur}", str(k)): _own_currency(v) for k, v in x.items()}
    return [_own_currency(v) for v in x] if isinstance(x, list) else x

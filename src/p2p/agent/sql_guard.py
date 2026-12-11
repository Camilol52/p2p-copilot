"""Validates SQL written by the LLM before it reaches the database (defense in depth, layer 1 of 3).

Layer 1 (here): parse with sqlglot; exactly one statement; only SELECT (with CTEs/unions); only allowed tables;
                no dangerous functions; a LIMIT is enforced.
Layer 2: the query runs as the `p2p_agent` role, which only has SELECT privileges.
Layer 3: inside a READ ONLY transaction with a statement timeout, always rolled back.
"""
from __future__ import annotations

import sqlglot
from sqlglot import exp

from p2p.db.conn import AGENT_TABLES

MAX_ROWS = 200
FORBIDDEN_FUNCS = {"pg_sleep", "pg_read_file", "pg_read_binary_file", "pg_ls_dir", "lo_import", "lo_export",
                   "dblink", "set_config", "pg_terminate_backend", "pg_cancel_backend", "copy", "query_to_xml",
                   "pg_stat_file", "current_setting"}


class UnsafeSQL(ValueError):
    pass


def validate(sql: str) -> str:
    """Returns the SQL to execute (with LIMIT enforced) or raises UnsafeSQL with a reason the model can act on."""
    try:
        stmts = [s for s in sqlglot.parse(sql, read="postgres") if s is not None]
    except sqlglot.errors.ParseError as e:
        raise UnsafeSQL(f"SQL does not parse: {str(e)[:200]}") from e
    if len(stmts) != 1:
        raise UnsafeSQL("exactly one SQL statement is allowed")
    tree = stmts[0]
    if not isinstance(tree, (exp.Select, exp.Union, exp.Intersect, exp.Except)):
        raise UnsafeSQL(f"only SELECT queries are allowed, got {tree.key.upper()}")
    for node in tree.walk():
        if isinstance(node, (exp.Insert, exp.Update, exp.Delete, exp.Create, exp.Drop, exp.Alter, exp.Command,
                             exp.Merge, exp.TruncateTable, exp.Grant)):
            raise UnsafeSQL(f"{node.key.upper()} is not allowed")
        if isinstance(node, exp.Lock) or (isinstance(node, exp.Select) and node.args.get("locks")):
            raise UnsafeSQL("row locks are not allowed")
        if isinstance(node, (exp.Anonymous, exp.Func)):
            name = (node.name if isinstance(node, exp.Anonymous) else node.sql_name()).lower()
            if name in FORBIDDEN_FUNCS or name.startswith("pg_"):
                raise UnsafeSQL(f"function {name} is not allowed")
    ctes = {c.alias_or_name.lower() for c in tree.find_all(exp.CTE)}
    for t in tree.find_all(exp.Table):
        name = t.name.lower()
        if t.args.get("db") and t.args["db"].name.lower() not in ("public",):
            raise UnsafeSQL(f"schema {t.args['db'].name} is not allowed")
        if name not in AGENT_TABLES and name not in ctes:
            raise UnsafeSQL(f"table {name} is not available. Allowed: {', '.join(AGENT_TABLES)}")
    limit = tree.args.get("limit") if isinstance(tree, exp.Select) else None
    if limit is None:
        tree = tree.limit(MAX_ROWS) if isinstance(tree, exp.Select) else exp.select("*").from_(
            tree.subquery("q")).limit(MAX_ROWS)
    else:
        try:
            if int(limit.expression.this) > MAX_ROWS:
                tree.set("limit", exp.Limit(expression=exp.Literal.number(MAX_ROWS)))
        except (AttributeError, ValueError, TypeError):
            tree.set("limit", exp.Limit(expression=exp.Literal.number(MAX_ROWS)))
    return tree.sql(dialect="postgres")


SCHEMA_DOC = """Tables (PostgreSQL). Money is NUMERIC in the row's currency; convert with fx_rates.rate_to_usd.
sites(site_id, code[BOG|MDE|MEX], name, city, country, currency)
suppliers(supplier_id, code, name, tax_id, country, currency, invoice_channel, lead_time_days)
products(product_id, sku, description, category, pack_size, list_price_usd, supplier_id)
contracts(contract_id, code, supplier_id, start_date, end_date, currency, payment_terms_days, price_tolerance_pct)
contract_prices(contract_id, product_id, agreed_price)
purchase_orders(po_id, po_number, supplier_id, site_id, order_date, currency, status[draft|approved|rejected|received], created_by, approved_by)
po_lines(po_line_id, po_id, line_no, product_id, qty, unit_price)
goods_receipts(gr_id, gr_number, po_id, received_date)   gr_lines(gr_line_id, gr_id, po_line_id, qty_received)
invoices(invoice_id, invoice_number, supplier_id, po_number, issue_date, due_date, currency, subtotal, tax_total, total, status[matched|exception|needs_review], extraction)
invoice_lines(invoice_line_id, invoice_id, line_no, product_id, item_code, description, qty, unit_price, line_total, tax_rate)
match_exceptions(exception_id, invoice_id, invoice_line_id, type, severity, expected, actual, amount_impact, message, status)
sales(sale_date, site_id, product_id, qty, revenue)  -- revenue in the site's currency
inventory(site_id, product_id, on_hand, as_of)   fx_rates(currency, rate_to_usd)
forecasts(site_id, product_id, week_start, yhat, model)
secop_contracts(contract_id, entity, department, city, category, modality, signed_at, supplier, supplier_nit, is_sme, value_cop, billed_cop, paid_cop, implausible)  -- REAL Colombian public procurement (SECOP II goods contracts since 2025, COP). Always filter "not implausible" when summing value_cop."""

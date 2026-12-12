"""Business metrics. Every amount is converted to USD with the fx_rates table so different currencies are never
added together. These functions are used by the dashboard AND by the agent as tools: the agent reads numbers
computed here, it does not compute them itself."""
from __future__ import annotations

from datetime import timedelta

import pandas as pd

from p2p.db.conn import read_df
from p2p.workspace import today, year_end, year_start


def _records(df: pd.DataFrame) -> list[dict]:
    return df.round(2).to_dict(orient="records")


def spend_by_supplier(start: str | None = None, end: str | None = None) -> pd.DataFrame:
    return read_df("""
        select s.code supplier, s.name, s.country, count(*) invoices,
               round(sum(i.subtotal * fx.rate_to_usd), 2)::float spend_usd
        from invoices i join suppliers s using (supplier_id) join fx_rates fx on fx.currency=i.currency
        where i.issue_date between cast(:start as date) and cast(:end as date)
          and i.invoice_id not in (select invoice_id from match_exceptions where type='duplicate_invoice')
        group by 1,2,3 order by spend_usd desc""", {"start": start or year_start(), "end": end or year_end()})


def spend_by_month() -> pd.DataFrame:
    return read_df("""
        select to_char(date_trunc('month', i.issue_date), 'YYYY-MM') as month, s.code supplier,
               round(sum(i.subtotal * fx.rate_to_usd), 2)::float spend_usd
        from invoices i join suppliers s using (supplier_id) join fx_rates fx on fx.currency=i.currency
        where i.invoice_id not in (select invoice_id from match_exceptions where type='duplicate_invoice')
        group by 1,2 order by 1,2""")


def exceptions(status: str = "open", supplier: str | None = None, type_: str | None = None) -> pd.DataFrame:
    return read_df("""
        select e.exception_id, i.invoice_number, s.code supplier, s.name supplier_name, i.po_number, i.issue_date,
               e.type, e.severity, e.expected, e.actual, i.currency, e.amount_impact::float amount_impact,
               round(e.amount_impact * fx.rate_to_usd, 2)::float impact_usd, e.message, e.status
        from match_exceptions e join invoices i using (invoice_id) left join suppliers s using (supplier_id)
        join fx_rates fx on fx.currency=i.currency
        where e.status = :status and (cast(:sup as text) is null or s.code = cast(:sup as text))
          and (cast(:typ as text) is null or e.type = cast(:typ as text))
        order by impact_usd desc nulls last""", {"status": status, "sup": supplier, "typ": type_})


def exceptions_summary() -> pd.DataFrame:
    return read_df("""
        select e.type, count(*) n, round(sum(e.amount_impact * fx.rate_to_usd), 2)::float money_at_risk_usd
        from match_exceptions e join invoices i using (invoice_id) join fx_rates fx on fx.currency=i.currency
        where e.status='open' group by 1 order by 3 desc""")


def sales_by_category(start: str | None = None, end: str | None = None, site: str | None = None) -> pd.DataFrame:
    """Revenue, cost of goods (contract price) and gross margin per category, in USD."""
    return read_df("""
        with s as (
            select sa.product_id, sa.site_id, sum(sa.qty) qty, sum(sa.revenue * fx.rate_to_usd) revenue_usd
            from sales sa join sites si using (site_id) join fx_rates fx on fx.currency=si.currency
            where sa.sale_date between cast(:start as date) and cast(:end as date)
              and (cast(:site as text) is null or si.code = cast(:site as text))
            group by 1,2)
        select p.category, round(sum(s.revenue_usd),2)::float revenue_usd,
               round(sum(s.qty * cp.agreed_price * fx.rate_to_usd),2)::float cogs_usd,
               round(1 - sum(s.qty * cp.agreed_price * fx.rate_to_usd) / nullif(sum(s.revenue_usd),0), 4)::float
                 gross_margin
        from s join products p using (product_id) join contracts ct on ct.supplier_id=p.supplier_id
        join contract_prices cp on cp.contract_id=ct.contract_id and cp.product_id=p.product_id
        join fx_rates fx on fx.currency=ct.currency
        group by 1 order by revenue_usd desc""",
                   {"start": start or year_start(), "end": end or year_end(), "site": site})


def top_products(n: int = 10, start: str | None = None, end: str | None = None,
                 site: str | None = None) -> pd.DataFrame:
    return read_df("""
        select p.sku, p.description, p.category, sum(sa.qty)::float units,
               round(sum(sa.revenue * fx.rate_to_usd),2)::float revenue_usd
        from sales sa join products p using (product_id) join sites si using (site_id)
        join fx_rates fx on fx.currency=si.currency
        where sa.sale_date between cast(:start as date) and cast(:end as date)
          and (cast(:site as text) is null or si.code = cast(:site as text))
        group by 1,2,3 order by revenue_usd desc limit :n""",
                   {"n": int(n), "start": start or (today() - timedelta(days=99)).isoformat(),
                    "end": end or today().isoformat(), "site": site})


def slow_movers(min_weeks_cover: float = 12) -> pd.DataFrame:
    """Stock that will take too long to sell: weeks of cover = on hand / average weekly sales (last 8 weeks)."""
    return read_df("""
        with w as (select site_id, product_id, sum(qty)/8.0 weekly from sales
                   where sale_date > cast(:day as date) - 56 group by 1,2)
        select si.code site, p.sku, p.description, i.on_hand::float on_hand, round(coalesce(w.weekly,0),1)::float
               avg_weekly_sales, case when coalesce(w.weekly,0)=0 then null
               else round(i.on_hand / w.weekly, 1) end::float weeks_of_cover,
               round(i.on_hand * cp.agreed_price * fx.rate_to_usd, 2)::float stock_value_usd
        from inventory i join sites si using (site_id) join products p using (product_id)
        left join w using (site_id, product_id)
        join contracts ct on ct.supplier_id=p.supplier_id
        join contract_prices cp on cp.contract_id=ct.contract_id and cp.product_id=p.product_id
        join fx_rates fx on fx.currency=ct.currency
        where i.on_hand > 0 and (w.weekly is null or i.on_hand / w.weekly >= :m)
        order by stock_value_usd desc""", {"m": min_weeks_cover, "day": today().isoformat()})


def supplier_performance() -> pd.DataFrame:
    """On-time delivery (received within contract lead time), fill rate (received / ordered), invoice accuracy."""
    return read_df("""
        with d as (
            select po.supplier_id, po.po_id,
                   (gr.received_date - po.order_date) <= s.lead_time_days on_time
            from purchase_orders po join goods_receipts gr using (po_id) join suppliers s using (supplier_id)),
        f as (
            select po.supplier_id, sum(gl.qty_received) / sum(pl.qty) fill
            from purchase_orders po join po_lines pl using (po_id) join gr_lines gl using (po_line_id)
            group by 1),
        a as (
            select i.supplier_id, count(*) n,
                   count(*) filter (where i.status='exception') with_exceptions
            from invoices i group by 1)
        select s.code supplier, s.name, s.lead_time_days,
               round(avg(d.on_time::int), 3)::float on_time_rate, round(max(f.fill), 3)::float fill_rate,
               max(a.n) invoices, round(1 - max(a.with_exceptions)::numeric / nullif(max(a.n),0), 3)::float
                 invoice_accuracy
        from suppliers s left join d using (supplier_id) left join f using (supplier_id)
        left join a using (supplier_id)
        group by 1,2,3 order by 1""")


def price_variance() -> pd.DataFrame:
    """Average invoiced unit price vs contract price, by supplier."""
    return read_df("""
        select s.code supplier, count(*) lines,
               round(avg((il.unit_price - cp.agreed_price) / nullif(cp.agreed_price, 0)) * 100, 3)::float avg_variance_pct,
               round(max((il.unit_price - cp.agreed_price) / nullif(cp.agreed_price, 0)) * 100, 3)::float max_variance_pct
        from invoice_lines il join invoices i using (invoice_id) join suppliers s using (supplier_id)
        join contracts ct on ct.supplier_id=s.supplier_id
        join contract_prices cp on cp.contract_id=ct.contract_id and cp.product_id=il.product_id
        group by 1 order by avg_variance_pct desc""")


def overview() -> dict:
    o = read_df("""
        select
          (select count(*) from invoices) invoices,
          (select count(*) from invoices where status='exception') invoices_with_exceptions,
          (select count(*) from invoices where status='needs_review') invoices_needing_review,
          (select round(sum(e.amount_impact * fx.rate_to_usd),2) from match_exceptions e join invoices i
             using (invoice_id) join fx_rates fx on fx.currency=i.currency where e.status='open')::float
             money_at_risk_usd,
          (select round(sum(i.subtotal * fx.rate_to_usd),2) from invoices i join fx_rates fx
             on fx.currency=i.currency where i.issue_date >= cast(:y as date))::float spend_ytd_usd,
          (select count(*) from purchase_orders where status='draft') draft_pos,
          (select count(*) from purchase_orders where status='approved') open_pos""", {"y": year_start()}).iloc[0].to_dict()
    return {k: (None if pd.isna(v) else v) for k, v in o.items()}

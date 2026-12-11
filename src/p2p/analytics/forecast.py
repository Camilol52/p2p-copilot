"""Weekly demand forecasting per site x product with classic statistical models (no LLM: numbers come from
models that can be backtested).

Method: several candidate models per series, rolling-origin backtest on the last weeks, pick the model with the
lowest MAE for each series, report accuracy against a naive baseline, refit and forecast ahead.
"""
from __future__ import annotations

import warnings

import numpy as np
import pandas as pd

from p2p.db.conn import connection, read_df

HORIZON = 8          # weeks forecast ahead
CV_WINDOWS = 3
CV_H = 4


def weekly_series() -> pd.DataFrame:
    df = read_df("""select site_id, product_id, date_trunc('week', sale_date)::date ds, sum(qty)::float y
                    from sales group by 1,2,3""")
    df["unique_id"] = df.site_id.astype(str) + "_" + df.product_id.astype(str)
    # complete the weekly grid with zeros (a week without sales is information, not missing data)
    weeks = pd.date_range(df.ds.min(), df.ds.max(), freq="W-MON")
    full = pd.MultiIndex.from_product([df.unique_id.unique(), weeks], names=["unique_id", "ds"])
    df["ds"] = pd.to_datetime(df.ds)
    s = df.set_index(["unique_id", "ds"]).y.reindex(full, fill_value=0.0).reset_index()
    # the last week is partial (history ends mid-week): drop it
    return s[s.ds < s.ds.max()]


def run(verbose: bool = True) -> dict:
    from statsforecast import StatsForecast
    from statsforecast.models import AutoETS, Naive, SeasonalNaive, WindowAverage, AutoTheta

    warnings.filterwarnings("ignore")
    y = weekly_series()
    models = [Naive(), SeasonalNaive(season_length=52), WindowAverage(window_size=4),
              WindowAverage(window_size=12, alias="WindowAverage12"), AutoETS(season_length=1),
              AutoTheta(season_length=1)]
    sf = StatsForecast(models=models, freq="W-MON", n_jobs=1, fallback_model=WindowAverage(window_size=4))
    cv = sf.cross_validation(df=y, h=CV_H, n_windows=CV_WINDOWS, step_size=CV_H)
    names = [m.alias if hasattr(m, "alias") else str(m) for m in models]
    names = [c for c in cv.columns if c not in ("unique_id", "ds", "cutoff", "y")]
    err = cv[names].sub(cv.y, axis=0).abs()
    err["unique_id"] = cv.unique_id
    mae = err.groupby("unique_id").mean()
    best = mae.idxmin(axis=1)
    sums = cv.groupby("unique_id").y.sum()

    # residual spread of the chosen model (for safety stock)
    resid = {}
    for uid, g in cv.groupby("unique_id"):
        resid[uid] = float(np.std(g[best[uid]] - g.y, ddof=1)) if len(g) > 1 else 0.0

    fc = sf.forecast(df=y, h=HORIZON)
    fc = fc.reset_index() if "unique_id" not in fc.columns else fc
    rows = []
    for uid, g in fc.groupby("unique_id"):
        m = best[uid]
        for r in g.itertuples(index=False):
            rows.append((uid, r.ds, max(0.0, float(getattr(r, m))), m))

    with connection() as c:
        c.execute("delete from forecasts")
        c.execute("delete from forecast_accuracy")
        with c.cursor().copy("copy forecasts(site_id, product_id, week_start, yhat, model) from stdin") as cp:
            for uid, ds, yhat, m in rows:
                s, p = uid.split("_")
                cp.write_row((int(s), int(p), pd.Timestamp(ds).date(), round(yhat, 2), m))
        for uid in mae.index:
            s, p = uid.split("_")
            total = sums[uid]
            c.execute("insert into forecast_accuracy values (%s,%s,%s,%s,%s,%s,%s)",
                      (int(s), int(p), best[uid], round(float(mae.loc[uid, best[uid]]), 3),
                       round(float(mae.loc[uid, best[uid]] * len(cv[cv.unique_id == uid]) / total), 4)
                       if total else None, round(float(mae.loc[uid, "Naive"]), 3), round(resid[uid], 3)))

    # aggregate accuracy (WAPE = sum |error| / sum actual), chosen model vs naive baseline
    chosen_err = sum(err.loc[err.unique_id == u, best[u]].sum() for u in mae.index)
    naive_err = err["Naive"].sum()
    total = cv.y.sum()
    summary = dict(series=len(mae), weeks_history=int(y.ds.nunique()),
                   wape_selected=round(chosen_err / total, 4), wape_naive=round(naive_err / total, 4),
                   improvement_vs_naive=round(1 - chosen_err / naive_err, 4),
                   models_chosen=best.value_counts().to_dict())
    if verbose:
        print(summary)
    return summary


def reorder_suggestions(site_code: str | None = None, service_level_z: float = 1.65,
                        review_weeks: int = 2) -> pd.DataFrame:
    """Order-up-to policy: target = forecast demand over (lead time + review period) + safety stock.
    Safety stock = z * sigma_weekly * sqrt(lead time + review, in weeks). Suggested qty rounded up to pack."""
    df = read_df("""
        with fc as (
            select f.site_id, f.product_id, f.week_start, f.yhat from forecasts f),
        onorder as (
            select po.site_id, pl.product_id, sum(pl.qty) qty from purchase_orders po
            join po_lines pl using (po_id)
            where po.status in ('approved') group by 1,2)
        select s.code site, s.site_id, p.product_id, p.sku, p.description, p.category, p.pack_size, su.code supplier,
               su.name supplier_name, su.lead_time_days, su.currency, cp.agreed_price,
               coalesce(i.on_hand,0)::float on_hand, coalesce(o.qty,0)::float on_order,
               fa.resid_std::float sigma, fa.model,
               exists (select 1 from purchase_orders dp join po_lines dl using (po_id) where dp.status='draft'
                       and dp.site_id=s.site_id and dl.product_id=p.product_id) in_draft,
               (select array_agg(yhat::float order by week_start) from fc
                 where fc.site_id=s.site_id and fc.product_id=p.product_id) weekly
        from sites s cross join products p
        join suppliers su on su.supplier_id=p.supplier_id
        join contracts ct on ct.supplier_id=su.supplier_id
        join contract_prices cp on cp.contract_id=ct.contract_id and cp.product_id=p.product_id
        join forecast_accuracy fa on fa.site_id=s.site_id and fa.product_id=p.product_id
        left join inventory i on i.site_id=s.site_id and i.product_id=p.product_id
        left join onorder o on o.site_id=s.site_id and o.product_id=p.product_id
        where (cast(:site as text) is null or s.code = cast(:site as text))""", {"site": site_code})
    out = []
    for r in df.itertuples(index=False):
        weeks = (r.lead_time_days / 7.0) + review_weeks
        w = list(r.weekly or [])
        full, frac = int(weeks), weeks - int(weeks)
        demand = sum(w[:full]) + (w[full] * frac if full < len(w) else 0.0)
        safety = service_level_z * (r.sigma or 0.0) * np.sqrt(weeks)
        target = demand + safety
        position = r.on_hand + r.on_order
        need = max(0.0, target - position)
        qty = int(np.ceil(need / r.pack_size) * r.pack_size) if need > 0 else 0
        weekly_rate = (w[0] if w else 0.0)
        cover_weeks = (r.on_hand / weekly_rate) if weekly_rate > 0 else None
        out.append(dict(site=r.site, sku=r.sku, description=r.description, category=r.category,
                        supplier=r.supplier, supplier_name=r.supplier_name, currency=r.currency,
                        on_hand=r.on_hand, on_order=r.on_order, forecast_lt_review=round(demand, 1),
                        safety_stock=round(safety, 1), suggested_qty=qty,
                        unit_price=float(r.agreed_price), amount=round(qty * float(r.agreed_price), 2),
                        weeks_of_cover=None if cover_weeks is None else round(cover_weeks, 1),
                        stockout_risk=bool(cover_weeks is not None and cover_weeks < r.lead_time_days / 7.0),
                        in_draft=bool(r.in_draft), model=r.model))
    return pd.DataFrame(out)


if __name__ == "__main__":
    run()

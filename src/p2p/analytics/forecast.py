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
SUGGESTION = ["site", "sku", "description", "category", "supplier", "supplier_name", "currency", "on_hand", "on_order",
              "forecast_lt_review", "safety_stock", "suggested_qty", "unit_price", "amount", "weeks_of_cover", "stockout_risk",
              "in_draft", "model"]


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
    return s[s.ds < s.ds.max()] if s.ds.nunique() > 1 else s


def _average(y: pd.DataFrame) -> tuple[list[tuple], dict[str, tuple]]:
    """Plain 4-week average, for series with little history or little weight. Its error is also measured on the past: each
    week is compared with the average of the weeks before it, and with simply repeating the previous week."""
    w = y.pivot(index="unique_id", columns="ds", values="y").sort_index(axis=1)
    v = w.to_numpy()
    n = v.shape[1]
    days = [w.columns[-1] + pd.Timedelta(weeks=k) for k in range(1, HORIZON + 1)]
    level = v[:, -4:].mean(axis=1)
    past = range(max(1, n - CV_WINDOWS * CV_H), n)
    err = np.column_stack([v[:, max(0, t - 4):t].mean(axis=1) - v[:, t] for t in past]) if len(past) else np.zeros((len(v), 1))
    naive = np.column_stack([v[:, t - 1] - v[:, t] for t in past]) if len(past) else np.zeros((len(v), 1))
    total = v[:, list(past)].sum(axis=1) if len(past) else np.zeros(len(v))
    rows, acc = [], {}
    for i, uid in enumerate(w.index):
        rows += [(uid, d, max(0.0, float(level[i])), "Average4") for d in days]
        mae = float(np.abs(err[i]).mean())
        acc[uid] = ("Average4", mae, float(np.abs(err[i]).sum() / total[i]) if total[i] > 0 else None,
                    float(np.abs(naive[i]).mean()), float(err[i].std(ddof=1)) if err.shape[1] > 1 else 0.0)
    return rows, acc


def _save(rows: list[tuple], acc: dict[str, tuple]) -> None:
    with connection() as c:
        c.execute("delete from forecasts")
        c.execute("delete from forecast_accuracy")
        with c.cursor().copy("copy forecasts(site_id, product_id, week_start, yhat, model) from stdin") as cp:
            for uid, ds, yhat, m in rows:
                s, p = uid.split("_")
                cp.write_row((int(s), int(p), pd.Timestamp(ds).date(), round(yhat, 2), m))
        for uid, (m, mae, wape, naive, sigma) in acc.items():
            s, p = uid.split("_")
            c.execute("insert into forecast_accuracy values (%s,%s,%s,%s,%s,%s,%s)",
                      (int(s), int(p), m, round(mae, 3), None if wape is None else round(min(wape, 9999), 4), round(naive, 3), round(sigma, 3)))


def run(verbose: bool = True, limit: int | None = None) -> dict:
    """``limit``: only the series that sell the most get the full model contest; the rest use a plain average."""
    from statsforecast import StatsForecast
    from statsforecast.models import AutoETS, Naive, SeasonalNaive, WindowAverage, AutoTheta

    warnings.filterwarnings("ignore")
    y = weekly_series()
    rest_rows, rest_acc = [], {}
    if limit is not None:
        if y.ds.nunique() < 26:         # under half a year there is not enough past to compare models fairly
            if y.empty:
                _save([], {})
                return dict(series=0)
            _save(*_average(y))
            return dict(series=int(y.unique_id.nunique()))
        top = set(y.groupby("unique_id").y.sum().nlargest(limit).index)
        if len(top) < y.unique_id.nunique():
            rest_rows, rest_acc = _average(y[~y.unique_id.isin(top)])
            y = y[y.unique_id.isin(top)]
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

    acc = {}
    for uid in mae.index:
        total = sums[uid]
        acc[uid] = (best[uid], float(mae.loc[uid, best[uid]]),
                    float(mae.loc[uid, best[uid]] * len(cv[cv.unique_id == uid]) / total) if total > 0 else None,
                    float(mae.loc[uid, "Naive"]), resid[uid])
    _save(rows + rest_rows, acc | rest_acc)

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
    return pd.DataFrame(out, columns=SUGGESTION)


if __name__ == "__main__":
    run()

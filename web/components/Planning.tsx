"use client";
import { useEffect, useState } from "react";

import { ChartCard, ForecastLine } from "@/components/charts";
import { fmtMoney, fmtNum, get, post } from "@/lib/api";
import { Lang, t } from "@/lib/i18n";

type Row = {
  site: string; sku: string; description: string; supplier: string; supplier_name: string; currency: string; on_hand: number;
  on_order: number; forecast_lt_review: number; safety_stock: number; suggested_qty: number; unit_price: number; amount: number;
  weeks_of_cover: number | null; stockout_risk: boolean; model: string;
};
type Series = { history: { week: string; qty: number }[]; forecast: { week: string; qty: number }[]; accuracy: { model: string; mae: number; wape: number; naive_mae: number } | null };
type Draft = { po_number: string; supplier: string; lines: number; amount: number; currency: string; amount_usd: number; required_approver: string };

export default function Planning({ lang }: { lang: Lang }) {
  const [site, setSite] = useState("BOG");
  const [rows, setRows] = useState<Row[]>([]);
  const [sel, setSel] = useState<Row | null>(null);
  const [series, setSeries] = useState<Series | null>(null);
  const [drafts, setDrafts] = useState<Draft[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [onlyBuy, setOnlyBuy] = useState(true);

  useEffect(() => {
    get<Row[]>(`/api/reorder/${site}`).then((r) => {
      setRows(r);
      setSel(r.find((x) => x.suggested_qty > 0) ?? r[0] ?? null);
    });
  }, [site]);

  useEffect(() => {
    if (sel) get<Series>(`/api/forecast/${sel.site}/${sel.sku}`).then(setSeries);
  }, [sel]);

  const createDrafts = async () => {
    setBusy(true);
    try {
      setDrafts(await post<Draft[]>("/api/purchase-orders/draft", { site }));
      setRows(await get<Row[]>(`/api/reorder/${site}`));
    } finally {
      setBusy(false);
    }
  };

  const shown = rows.filter((r) => !onlyBuy || r.suggested_qty > 0 || r.stockout_risk);
  const acc = series?.accuracy;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-xs text-[var(--ink-2)]">{t("site", lang)}</span>
        <div className="seg">
          {["BOG", "MDE", "MEX"].map((s) => (
            <button key={s} aria-pressed={site === s} onClick={() => { setSite(s); setDrafts(null); }}>{s}</button>
          ))}
        </div>
        <label className="ml-4 flex items-center gap-1.5 text-xs text-[var(--ink-2)]">
          <input type="checkbox" checked={onlyBuy} onChange={(e) => setOnlyBuy(e.target.checked)} /> only items to buy or at risk
        </label>
        <button className="btn btn-primary ml-auto" disabled={busy} onClick={createDrafts}>{busy ? "…" : t("createDrafts", lang)}</button>
      </div>

      {drafts && (
        <div className="card p-4 text-sm">
          {drafts.length === 0 ? "Nothing to order right now." : (
            <>
              <p className="mb-2 font-medium">{drafts.length} draft purchase orders created. They wait for approval in “Approvals”.</p>
              <ul className="space-y-1 text-xs">
                {drafts.map((d) => (
                  <li key={d.po_number}><span className="font-mono">{d.po_number}</span> · {d.supplier} · {d.lines} lines · {fmtMoney(d.amount, d.currency)} (USD {fmtNum(d.amount_usd, 2)}) · {t("requires", lang)}: <b>{d.required_approver}</b></li>
                ))}
              </ul>
            </>
          )}
        </div>
      )}

      {sel && (
        <ChartCard title={`${t("forecastFor", lang)} — ${sel.description} (${sel.site})`}
          subtitle={acc ? `Model chosen by backtest: ${acc.model} · MAE ${fmtNum(acc.mae, 1)} vs naive ${fmtNum(acc.naive_mae, 1)} units/week` : undefined}
          table={{ columns: ["Week", "Units", "Type"], rows: [...(series?.history ?? []).map((h) => [h.week.slice(0, 10), fmtNum(h.qty), "actual"]), ...(series?.forecast ?? []).map((f) => [f.week.slice(0, 10), fmtNum(f.qty), "forecast"])] }}>
          <ForecastLine history={series?.history ?? []} forecast={series?.forecast ?? []} />
        </ChartCard>
      )}

      <section className="card p-5">
        <div className="mb-3 flex items-center justify-between">
          <h3 className="text-sm font-semibold">{t("reorder", lang)}</h3>
          <span className="text-xs text-[var(--ink-2)]">order-up-to: forecast over lead time + 2 weeks + safety stock (95% service), rounded to pack size</span>
        </div>
        <div className="max-h-[28rem] overflow-auto">
          <table className="data-table">
            <thead><tr><th>SKU</th><th>Product</th><th>Supplier</th><th>On hand</th><th>On order</th><th>Weeks of cover</th><th>Forecast LT+2w</th><th>Safety</th><th>Buy</th><th>Amount</th></tr></thead>
            <tbody>
              {shown.map((r) => (
                <tr key={r.sku} onClick={() => setSel(r)} className={`cursor-pointer ${sel?.sku === r.sku ? "bg-[var(--plane)]" : ""}`}>
                  <td className="font-mono text-[11px]">{r.sku}</td>
                  <td className="max-w-[14rem] truncate" title={r.description}>{r.description}</td>
                  <td>{r.supplier}</td>
                  <td>{fmtNum(r.on_hand)}</td>
                  <td>{fmtNum(r.on_order)}</td>
                  <td>
                    {r.stockout_risk ? <span className="badge"><span className="dot" style={{ background: "var(--critical)" }} />{r.weeks_of_cover ?? 0} · risk</span> : fmtNum(r.weeks_of_cover, 1)}
                  </td>
                  <td>{fmtNum(r.forecast_lt_review)}</td>
                  <td>{fmtNum(r.safety_stock)}</td>
                  <td className="font-medium">{r.suggested_qty ? fmtNum(r.suggested_qty) : "—"}</td>
                  <td className="whitespace-nowrap">{r.amount ? fmtMoney(r.amount, r.currency) : "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}

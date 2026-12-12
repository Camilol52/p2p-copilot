"use client";
import { useEffect, useState } from "react";

import { ChartCard, ForecastLine } from "@/components/charts";
import { fmtMoney, fmtNum, get, post } from "@/lib/api";
import { Lang, t } from "@/lib/i18n";
import { getSettings } from "@/lib/settings";
import { play } from "@/lib/sound";
import { cityName, L, message, roleName } from "@/lib/translate";
import { siteLabel, siteOr, useWorkspace } from "@/lib/workspace";

type Row = {
  site: string; sku: string; description: string; supplier: string; supplier_name: string; currency: string; on_hand: number;
  on_order: number; forecast_lt_review: number; safety_stock: number; suggested_qty: number; unit_price: number; amount: number;
  weeks_of_cover: number | null; stockout_risk: boolean; model: string;
};
type Series = { history: { week: string; qty: number }[]; forecast: { week: string; qty: number }[]; accuracy: { model: string; mae: number; wape: number; naive_mae: number } | null };
type Draft = { po_number: string; supplier: string; lines: number; amount: number; currency: string; amount_usd: number; required_approver: string };

export default function Planning({ lang }: { lang: Lang }) {
  const { sites, currency } = useWorkspace();
  const [site, setSite] = useState(() => siteOr(getSettings().site));
  const [rows, setRows] = useState<Row[]>([]);
  const [sel, setSel] = useState<Row | null>(null);
  const [series, setSeries] = useState<Series | null>(null);
  const [drafts, setDrafts] = useState<Draft[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [onlyBuy, setOnlyBuy] = useState(true);

  useEffect(() => {
    get<Row[]>(`/api/reorder/${site}`).then((r) => {
      setRows(r);
      setSel(r.find((x) => x.suggested_qty > 0) ?? r[0] ?? null);
    });
  }, [site]);

  useEffect(() => {
    if (sel) get<Series>(`/api/forecast/${sel.site}/${encodeURIComponent(sel.sku)}`).then(setSeries);
  }, [sel]);

  const createDrafts = async () => {
    setBusy(true);
    setErr("");
    try {
      const made = await post<Draft[]>("/api/purchase-orders/draft", { site });
      setDrafts(made);
      play(made.length ? "success" : "notify");
      setRows(await get<Row[]>(`/api/reorder/${site}`));
    } catch (e) {
      setErr(message(String(e), lang));
      play("error");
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
          {sites.map(({ code: s, ...name }) => (
            <button key={s} title={cityName(s, lang)} aria-pressed={site === s} onClick={() => { setSite(s); setDrafts(null); }}>{siteLabel({ code: s, ...name }, lang)}</button>
          ))}
        </div>
        <label className="ml-4 flex items-center gap-1.5 text-xs text-[var(--ink-2)]">
          <input type="checkbox" checked={onlyBuy} onChange={(e) => setOnlyBuy(e.target.checked)} /> {L(lang, "only items to buy or at risk", "solo lo que hay que comprar o está en riesgo")}
        </label>
        <button className="btn btn-primary ml-auto" data-sound="none" disabled={busy} onClick={createDrafts}>{busy ? "…" : t("createDrafts", lang)}</button>
      </div>

      {err && <div role="alert" className="card p-4 text-sm">{err}</div>}
      {drafts && (
        <div className="card p-4 text-sm">
          {drafts.length === 0 ? L(lang, "Nothing new to order: everything needed is already on order or in a draft awaiting approval.", "No hay nada nuevo por pedir: lo necesario ya está pedido o en un borrador por aprobar.") : (
            <>
              <p className="mb-2 font-medium">{L(lang, `${drafts.length} draft purchase orders created. They wait for a person in Approvals.`, `${drafts.length} borradores creados. Esperan a una persona en Aprobaciones.`)}</p>
              <ul className="space-y-1 text-xs">
                {drafts.map((d) => (
                  <li key={d.po_number}><span className="font-mono">{d.po_number}</span> · {d.supplier} · {d.lines} {L(lang, "lines", "líneas")} · {fmtMoney(d.amount, d.currency)}{d.currency !== currency && ` (${currency} ${fmtNum(d.amount_usd, 2)})`} · {t("requires", lang)}: <b>{roleName(d.required_approver, lang)}</b></li>
                ))}
              </ul>
            </>
          )}
        </div>
      )}

      {sel && (
        <ChartCard title={`${t("forecastFor", lang)}: ${sel.description} (${cityName(sel.site, lang)})`}
          subtitle={acc ? L(lang, `Model chosen by backtest: ${acc.model} · average error ${fmtNum(acc.mae, 1)} units a week, vs ${fmtNum(acc.naive_mae, 1)} for the naive method`, `Modelo elegido con datos pasados: ${acc.model} · error medio de ${fmtNum(acc.mae, 1)} unidades por semana, frente a ${fmtNum(acc.naive_mae, 1)} del método básico`) : undefined}
          table={{ columns: [L(lang, "Week", "Semana"), L(lang, "Units", "Unidades"), L(lang, "Type", "Tipo")], rows: [...(series?.history ?? []).map((h) => [h.week.slice(0, 10), fmtNum(h.qty), L(lang, "actual", "real")]), ...(series?.forecast ?? []).map((f) => [f.week.slice(0, 10), fmtNum(f.qty), L(lang, "forecast", "pronóstico")])] }}>
          <ForecastLine history={series?.history ?? []} forecast={series?.forecast ?? []} />
        </ChartCard>
      )}

      <section className="card p-5">
        <div className="mb-3 flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
          <h3 className="text-sm font-semibold">{t("reorder", lang)}</h3>
          <span className="text-xs text-[var(--ink-2)]">{L(lang, "Forecast until the next delivery + 2 weeks + safety stock, rounded to full packs", "Pronóstico hasta la próxima entrega + 2 semanas + reserva de seguridad, en paquetes completos")}</span>
        </div>
        <div className="max-h-[28rem] overflow-auto">
          <table className="data-table">
            <thead><tr><th>SKU</th><th>{L(lang, "Product", "Producto")}</th><th>{L(lang, "Supplier", "Proveedor")}</th><th>{L(lang, "On hand", "En bodega")}</th><th>{L(lang, "On order", "Pedido")}</th><th>{L(lang, "Weeks of cover", "Semanas de reserva")}</th><th>{L(lang, "Forecast", "Pronóstico")}</th><th>{L(lang, "Safety", "Seguridad")}</th><th>{L(lang, "Buy", "Comprar")}</th><th>{L(lang, "Amount", "Valor")}</th></tr></thead>
            <tbody>
              {shown.map((r) => (
                <tr key={r.sku} onClick={() => setSel(r)} className={`cursor-pointer ${sel?.sku === r.sku ? "bg-[var(--plane)]" : ""}`}>
                  <td className="font-mono text-[11px]">{r.sku}</td>
                  <td className="max-w-[14rem] truncate" title={r.description}>{r.description}</td>
                  <td>{r.supplier}</td>
                  <td>{fmtNum(r.on_hand)}</td>
                  <td>{fmtNum(r.on_order)}</td>
                  <td>
                    {r.stockout_risk ? <span className="badge"><span className="dot" style={{ background: "var(--critical)" }} />{fmtNum(r.weeks_of_cover ?? 0, 1)} · {L(lang, "risk", "riesgo")}</span> : fmtNum(r.weeks_of_cover, 1)}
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

"use client";
import { useEffect, useRef, useState } from "react";

import { Area, ChartCard, HBar, Ring, Spark, useCountUp } from "@/components/charts";
import { fmtPct, fmtShort, fmtTotal, get, useLive } from "@/lib/api";
import { Key, Lang, t } from "@/lib/i18n";
import { play } from "@/lib/sound";
import { actionName, category, entityName, exceptionType, L, roleName } from "@/lib/translate";

type OverviewT = {
  invoices: number; invoices_with_exceptions: number; invoices_needing_review: number; money_at_risk_usd: number;
  spend_ytd_usd: number; draft_pos: number; open_pos: number;
};
type Live = { overview: OverviewT; invoice_status: { status: string; n: number }[]; events: { audit_id: number; ts: string; actor: string; action: string; entity: string; entity_id: string | null }[] };
type Spend = { supplier: string; name: string; spend_usd: number; invoices: number };
type Month = { month: string; supplier: string; spend_usd: number };
type Risk = { type: string; n: number; money_at_risk_usd: number };
type Cat = { category: string; revenue_usd: number; cogs_usd: number; gross_margin: number };
type Perf = { supplier: string; name: string; lead_time_days: number; on_time_rate: number; fill_rate: number; invoice_accuracy: number };

function Stat({ label, value, format, sub, tone, spark, onClick }: {
  label: string; value: number | undefined; format: (v: number) => string; sub?: string; tone?: "critical";
  spark?: number[]; onClick?: () => void;
}) {
  const v = useCountUp(value);
  return (
    <button onClick={onClick} className="card rise group p-5 text-left transition-transform duration-200 hover:-translate-y-0.5">
      <div className="text-xs font-medium text-[var(--ink-2)]">{label}</div>
      <div className="mt-1.5 text-[28px] font-semibold leading-none tracking-tight tabular-nums"
        style={tone ? { color: "var(--critical)" } : undefined}>{value == null ? "—" : format(v)}</div>
      {sub && <div className="mt-2 text-xs text-[var(--ink-2)]">{sub}</div>}
      {spark && <div className="mt-3"><Spark values={spark} /></div>}
    </button>
  );
}

function pct(v: number, good: number, warn: number, lang: Lang) {
  const c = v >= good ? "var(--good)" : v >= warn ? "var(--warning)" : "var(--critical)";
  const label = v >= good ? "ok" : v >= warn ? L(lang, "watch", "atención") : L(lang, "low", "bajo");
  return (
    <span className="inline-flex items-center gap-1.5 tabular-nums">
      <span className="dot" style={{ background: c }} aria-hidden />{fmtPct(v)}<span className="sr-only">{label}</span>
    </span>
  );
}

export default function Overview({ lang, onOpen }: { lang: Lang; onOpen: (k: Key) => void }) {
  const { data: live, connected } = useLive<Live>();
  const [first, setFirst] = useState<OverviewT | null>(null);
  const [spend, setSpend] = useState<Spend[]>([]);
  const [months, setMonths] = useState<{ label: string; value: number }[]>([]);
  const [risk, setRisk] = useState<Risk[]>([]);
  const [cats, setCats] = useState<Cat[]>([]);
  const [perf, setPerf] = useState<Perf[]>([]);

  useEffect(() => {
    get<OverviewT>("/api/overview").then(setFirst);
    get<Spend[]>("/api/spend/suppliers").then(setSpend);
    get<Month[]>("/api/spend/monthly").then((rows) => {
      const by: Record<string, number> = {};
      rows.forEach((r) => (by[r.month] = (by[r.month] ?? 0) + r.spend_usd));
      setMonths(Object.entries(by).sort().map(([label, value]) => ({ label, value })));
    });
    get<Risk[]>("/api/exceptions/summary").then(setRisk);
    get<Cat[]>("/api/analytics/categories").then(setCats);
    get<Perf[]>("/api/analytics/suppliers").then(setPerf);
  }, []);

  // re-read the breakdowns whenever the live stream reports a change in exceptions
  const liveKey = live ? `${live.overview.invoices}-${live.overview.money_at_risk_usd}` : "";
  useEffect(() => {
    if (!liveKey) return;
    get<Risk[]>("/api/exceptions/summary").then(setRisk);
  }, [liveKey]);

  // A number that moves while you watch is also heard: up, down, or just "something happened".
  const prev = useRef<Live | null>(null);
  useEffect(() => {
    const p = prev.current;
    prev.current = live;
    if (!p || !live) return;
    const keys = ["money_at_risk_usd", "invoices_with_exceptions", "open_pos", "invoices"] as const;
    const k = keys.find((x) => live.overview[x] !== p.overview[x]);
    if (k) play(live.overview[k] > p.overview[k] ? "rise" : "fall");
    else if (live.events[0]?.audit_id !== p.events[0]?.audit_id) play("notify");
  }, [live]);

  const o = live?.overview ?? first;
  const status = live?.invoice_status ?? [];
  const total = status.reduce((s, x) => s + x.n, 0);
  const share = (k: string) => (total ? (status.find((x) => x.status === k)?.n ?? 0) / total : 0);
  const cum = months.reduce<number[]>((a, m) => [...a, (a.at(-1) ?? 0) + m.value], []);

  return (
    <div className="space-y-6">
      <div className="flex items-center gap-2 text-xs text-[var(--ink-2)]">
        <span className={`dot ${connected ? "live-dot" : ""}`} style={{ background: connected ? "var(--good)" : "var(--axis)" }} />
        {connected ? `${t("live", lang)} · ${L(lang, "updates as invoices, approvals and questions happen", "se actualiza con cada factura, aprobación y pregunta")}` : L(lang, "Connecting…", "Conectando…")}
      </div>

      <div className="grid grid-cols-2 gap-4 xl:grid-cols-4">
        <Stat label={t("spendYtd", lang)} value={o?.spend_ytd_usd} format={(v) => fmtTotal(v)} sub={`${o?.invoices ?? "—"} ${L(lang, "invoices", "facturas")}`} spark={cum} />
        <Stat label={t("atRisk", lang)} value={o?.money_at_risk_usd} format={(v) => fmtTotal(v)} tone="critical"
          sub={L(lang, "in invoices with open problems", "en facturas con problemas abiertos")} onClick={() => onOpen("invoices")} />
        <Stat label={t("withExceptions", lang)} value={o?.invoices_with_exceptions} format={(v) => Math.round(v).toString()}
          sub={o ? `${fmtPct(o.invoices_with_exceptions / o.invoices)} ${L(lang, "of invoices", "de las facturas")}` : ""} onClick={() => onOpen("invoices")} />
        <Stat label={t("openPos", lang)} value={o?.open_pos} format={(v) => Math.round(v).toString()}
          sub={`${o?.draft_pos ?? "—"} ${t("draftPos", lang)}`} onClick={() => onOpen("approvals")} />
      </div>

      <div className="grid gap-6 xl:grid-cols-[1.6fr_1fr]">
        <ChartCard title={t("spendByMonth", lang)} subtitle={L(lang, "Invoice subtotals converted to USD; duplicates excluded; December is month to date", "Subtotales de facturas en USD; sin duplicadas; diciembre va a la fecha")}
          table={{ columns: [L(lang, "Month", "Mes"), L(lang, "Spend (USD)", "Compras (USD)")], rows: months.map((m) => [m.label, fmtTotal(m.value)]) }}>
          <Area data={months} format={fmtShort} />
        </ChartCard>
        <section className="card rise p-6">
          <h3 className="text-[15px] font-semibold tracking-tight">{L(lang, "Invoice health", "Salud de las facturas")}</h3>
          <p className="mb-5 mt-0.5 text-xs text-[var(--ink-2)]">{L(lang, `Share of all ${total || ""} invoices, updated live`, `Parte de las ${total || ""} facturas, en vivo`)}</p>
          <div className="space-y-5">
            <Ring value={share("matched") + share("approved") + share("paid")} label={L(lang, "Clean match", "Todo coincide")} sub={L(lang, "PO, receipt and invoice agree", "orden, recibo y factura cuadran")} color="var(--good)" />
            <Ring value={share("exception")} label={L(lang, "Exception", "Con problemas")} sub={L(lang, "held until someone reviews it", "retenida hasta que alguien la revise")} color="var(--critical)" />
            <Ring value={share("needs_review")} label={L(lang, "Needs review", "Por revisar")} sub={L(lang, "the AI could not verify every figure", "la IA no pudo verificar todas las cifras")} color="var(--warning)" />
          </div>
        </section>
      </div>

      <div className="grid gap-6 xl:grid-cols-2">
        <ChartCard title={t("spendBySupplier", lang)}
          table={{ columns: [L(lang, "Supplier", "Proveedor"), L(lang, "Invoices", "Facturas"), L(lang, "Spend (USD)", "Compras (USD)")], rows: spend.map((s) => [s.name, s.invoices, fmtTotal(s.spend_usd)]) }}>
          <HBar data={spend.map((s) => ({ label: s.name, value: s.spend_usd, note: `${s.invoices} ${L(lang, "invoices", "facturas")}` }))} format={(v) => fmtTotal(v)} />
        </ChartCard>
        <ChartCard title={t("riskByType", lang)} subtitle={L(lang, "A duplicate puts the whole invoice at risk: it would be paid twice", "Una duplicada arriesga la factura completa: se pagaría dos veces")}
          table={{ columns: [L(lang, "Type", "Tipo"), L(lang, "Count", "Cantidad"), "USD"], rows: risk.map((r) => [exceptionType(r.type, lang), r.n, fmtTotal(r.money_at_risk_usd, 2)]) }}>
          <HBar data={risk.map((r) => ({ label: exceptionType(r.type, lang), value: r.money_at_risk_usd, note: `${r.n} ${L(lang, "exceptions", "excepciones")}` }))} format={(v) => fmtTotal(v)} />
        </ChartCard>
      </div>

      <div className="grid items-start gap-6 xl:grid-cols-[1fr_1fr_0.9fr]">
        <ChartCard title={t("marginByCat", lang)} subtitle={L(lang, "Revenue vs. contract cost of goods sold", "Ventas frente al costo pactado de lo vendido")}
          table={{ columns: [L(lang, "Category", "Categoría"), L(lang, "Revenue (USD)", "Ventas (USD)"), L(lang, "Cost (USD)", "Costo (USD)"), L(lang, "Margin", "Margen")], rows: cats.map((c) => [category(c.category, lang), fmtTotal(c.revenue_usd), fmtTotal(c.cogs_usd), fmtPct(c.gross_margin)]) }}>
          <HBar labelWidth="8.5rem" data={[...cats].sort((a, b) => b.gross_margin - a.gross_margin).map((c) => ({ label: category(c.category, lang), value: c.gross_margin * 100, note: `${L(lang, "revenue", "ventas")} ${fmtTotal(c.revenue_usd)}` }))}
            format={(v) => fmtPct(v / 100)} />
        </ChartCard>
        <section className="card rise p-6">
          <h3 className="mb-3 text-[15px] font-semibold tracking-tight">{t("supplierPerf", lang)}</h3>
          <div className="max-h-[22rem] overflow-auto rounded-xl">
            <table className="data-table">
              <thead><tr><th>{L(lang, "Supplier", "Proveedor")}</th><th>{L(lang, "On time", "A tiempo")}</th><th>{L(lang, "Complete", "Completo")}</th><th>{L(lang, "Clean inv.", "Sin errores")}</th></tr></thead>
              <tbody>
                {perf.map((p) => (
                  <tr key={p.supplier}>
                    <td className="max-w-[6.5rem] truncate" title={`${p.name} · ${L(lang, "lead time", "entrega en")} ${p.lead_time_days} d`}>{p.name}</td>
                    <td>{pct(p.on_time_rate, 0.9, 0.85, lang)}</td>
                    <td>{pct(p.fill_rate, 0.98, 0.95, lang)}</td>
                    <td>{pct(p.invoice_accuracy, 0.9, 0.85, lang)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="mt-3 text-[11px] text-[var(--ink-3)]">{L(lang, "Green ok, amber watch, red low. On time 90/85%, complete 98/95%, clean 90/85%.", "Verde bien, ámbar atención, rojo bajo. A tiempo 90/85 %, completo 98/95 %, sin errores 90/85 %.")}</p>
        </section>
        <section className="card rise p-6">
          <div className="mb-3 flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
            <h3 className="text-[15px] font-semibold tracking-tight">{t("activity", lang)}</h3>
            <span className="badge"><span className={`dot ${connected ? "live-dot" : ""}`} style={{ background: connected ? "var(--good)" : "var(--axis)" }} />{t("live", lang)}</span>
          </div>
          <ol className="space-y-1">
            {(live?.events ?? []).map((e) => (
              <li key={e.audit_id} className="flash rounded-xl px-2 py-2">
                <div className="flex items-baseline justify-between gap-2">
                  <span className="text-[13px] font-medium">{actionName(e.action, lang)}</span>
                  <span className="whitespace-nowrap text-[11px] tabular-nums text-[var(--ink-3)]">{new Date(e.ts).toLocaleTimeString(lang === "es" ? "es-CO" : "en-US", { hour: "numeric", minute: "2-digit" })}</span>
                </div>
                <div className="truncate text-[11px] text-[var(--ink-2)]">{roleName(e.actor, lang)}{e.entity_id ? ` · ${e.entity === "purchase_order" ? "" : entityName(e.entity, lang) + " "}${e.entity_id}` : ""}</div>
              </li>
            ))}
          </ol>
        </section>
      </div>
    </div>
  );
}

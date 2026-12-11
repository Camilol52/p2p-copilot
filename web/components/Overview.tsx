"use client";
import { useEffect, useState } from "react";

import { Area, ChartCard, HBar, Ring, Spark, useCountUp } from "@/components/charts";
import { fmtUSD, get, useLive } from "@/lib/api";
import { Key, Lang, t } from "@/lib/i18n";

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

const TYPE_LABEL: Record<string, string> = {
  duplicate_invoice: "Duplicate invoice", tax_error: "Tax error", qty_over_received: "Billed > received",
  price_over_contract: "Price over contract", arithmetic_error: "Arithmetic error", unknown_item: "Item not on PO",
  missing_po: "Missing PO", no_goods_receipt: "No goods receipt",
};
const ACTION: Record<string, string> = {
  ingest: "Invoice read", ingest_failed: "Invoice rejected", three_way_match: "Three-way match",
  agent_question: "Copilot answered", draft_po: "Draft PO created", approved: "PO approved", rejected: "PO rejected",
  exception_resolved: "Exception resolved", exception_dismissed: "Exception dismissed", seed: "Demo data loaded",
  index_documents: "Contracts indexed", secop_download: "Public data loaded", secop_sync: "Public data synced",
};
const ENTITY: Record<string, string> = { invoice: "invoice", match_exception: "exception" };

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

function pct(v: number, good: number, warn: number) {
  const c = v >= good ? "var(--good)" : v >= warn ? "var(--warning)" : "var(--critical)";
  const label = v >= good ? "ok" : v >= warn ? "watch" : "low";
  return (
    <span className="inline-flex items-center gap-1.5 tabular-nums">
      <span className="dot" style={{ background: c }} aria-hidden />{(v * 100).toFixed(1)}%<span className="sr-only">{label}</span>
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

  const o = live?.overview ?? first;
  const status = live?.invoice_status ?? [];
  const total = status.reduce((s, x) => s + x.n, 0);
  const share = (k: string) => (total ? (status.find((x) => x.status === k)?.n ?? 0) / total : 0);
  const cum = months.reduce<number[]>((a, m) => [...a, (a.at(-1) ?? 0) + m.value], []);

  return (
    <div className="space-y-6">
      <div className="flex items-center gap-2 text-xs text-[var(--ink-2)]">
        <span className={`dot ${connected ? "live-dot" : ""}`} style={{ background: connected ? "var(--good)" : "var(--axis)" }} />
        {connected ? `${t("live", lang)} · updates as invoices, approvals and questions happen` : "Connecting to live stream…"}
      </div>

      <div className="grid grid-cols-2 gap-4 xl:grid-cols-4">
        <Stat label={t("spendYtd", lang)} value={o?.spend_ytd_usd} format={(v) => fmtUSD(v)} sub={`${o?.invoices ?? "—"} invoices`} spark={cum} />
        <Stat label={t("atRisk", lang)} value={o?.money_at_risk_usd} format={(v) => fmtUSD(v)} tone="critical"
          sub="open three-way-match exceptions" onClick={() => onOpen("invoices")} />
        <Stat label={t("withExceptions", lang)} value={o?.invoices_with_exceptions} format={(v) => Math.round(v).toString()}
          sub={o ? `${((o.invoices_with_exceptions / o.invoices) * 100).toFixed(1)}% of invoices` : ""} onClick={() => onOpen("invoices")} />
        <Stat label={t("openPos", lang)} value={o?.open_pos} format={(v) => Math.round(v).toString()}
          sub={`${o?.draft_pos ?? "—"} ${t("draftPos", lang)}`} onClick={() => onOpen("approvals")} />
      </div>

      <div className="grid gap-6 xl:grid-cols-[1.6fr_1fr]">
        <ChartCard title={t("spendByMonth", lang)} subtitle="Invoice subtotals converted to USD; duplicates excluded; December is month to date"
          table={{ columns: ["Month", "Spend (USD)"], rows: months.map((m) => [m.label, fmtUSD(m.value)]) }}>
          <Area data={months} format={(v) => (v >= 1000 ? `${Math.round(v / 1000)}K` : `${v}`)} />
        </ChartCard>
        <section className="card rise p-6">
          <h3 className="text-[15px] font-semibold tracking-tight">Invoice health</h3>
          <p className="mb-5 mt-0.5 text-xs text-[var(--ink-2)]">Share of all {total || ""} invoices, updated live</p>
          <div className="space-y-5">
            <Ring value={share("matched") + share("approved") + share("paid")} label="Clean match" sub="PO, receipt and invoice agree" color="var(--good)" />
            <Ring value={share("exception")} label="Exception" sub="held until someone reviews it" color="var(--critical)" />
            <Ring value={share("needs_review")} label="Needs review" sub="the AI could not verify every figure" color="var(--warning)" />
          </div>
        </section>
      </div>

      <div className="grid gap-6 xl:grid-cols-2">
        <ChartCard title={t("spendBySupplier", lang)}
          table={{ columns: ["Supplier", "Invoices", "Spend (USD)"], rows: spend.map((s) => [s.name, s.invoices, fmtUSD(s.spend_usd)]) }}>
          <HBar data={spend.map((s) => ({ label: s.name, value: s.spend_usd, note: `${s.invoices} invoices` }))} format={(v) => fmtUSD(v)} />
        </ChartCard>
        <ChartCard title={t("riskByType", lang)} subtitle="Duplicates dominate: the full invoice amount would be paid twice"
          table={{ columns: ["Type", "Count", "USD"], rows: risk.map((r) => [TYPE_LABEL[r.type] ?? r.type, r.n, fmtUSD(r.money_at_risk_usd, 2)]) }}>
          <HBar data={risk.map((r) => ({ label: TYPE_LABEL[r.type] ?? r.type, value: r.money_at_risk_usd, note: `${r.n} exceptions` }))} format={(v) => fmtUSD(v)} />
        </ChartCard>
      </div>

      <div className="grid items-start gap-6 xl:grid-cols-[1fr_1fr_0.9fr]">
        <ChartCard title={t("marginByCat", lang)} subtitle="Revenue vs. contract cost of goods sold"
          table={{ columns: ["Category", "Revenue (USD)", "COGS (USD)", "Margin"], rows: cats.map((c) => [c.category, fmtUSD(c.revenue_usd), fmtUSD(c.cogs_usd), `${(c.gross_margin * 100).toFixed(1)}%`]) }}>
          <HBar labelWidth="8.5rem" data={[...cats].sort((a, b) => b.gross_margin - a.gross_margin).map((c) => ({ label: c.category, value: c.gross_margin * 100, note: `revenue ${fmtUSD(c.revenue_usd)}` }))}
            format={(v) => `${v.toFixed(1)}%`} />
        </ChartCard>
        <section className="card rise p-6">
          <h3 className="mb-3 text-[15px] font-semibold tracking-tight">{t("supplierPerf", lang)}</h3>
          <div className="max-h-[22rem] overflow-auto rounded-xl">
            <table className="data-table">
              <thead><tr><th>Supplier</th><th>On time</th><th>Fill</th><th>Clean inv.</th></tr></thead>
              <tbody>
                {perf.map((p) => (
                  <tr key={p.supplier}>
                    <td className="max-w-[9rem] truncate" title={`${p.name} · lead time ${p.lead_time_days} d`}>{p.name}</td>
                    <td>{pct(p.on_time_rate, 0.9, 0.85)}</td>
                    <td>{pct(p.fill_rate, 0.98, 0.95)}</td>
                    <td>{pct(p.invoice_accuracy, 0.9, 0.85)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="mt-3 text-[11px] text-[var(--ink-3)]">Green ok, amber watch, red low. On time 90/85%, fill 98/95%, clean 90/85%.</p>
        </section>
        <section className="card rise p-6">
          <div className="mb-3 flex items-center justify-between">
            <h3 className="text-[15px] font-semibold tracking-tight">{t("activity", lang)}</h3>
            <span className="badge"><span className={`dot ${connected ? "live-dot" : ""}`} style={{ background: connected ? "var(--good)" : "var(--axis)" }} />{t("live", lang)}</span>
          </div>
          <ol className="space-y-1">
            {(live?.events ?? []).map((e) => (
              <li key={e.audit_id} className="flash rounded-xl px-2 py-2">
                <div className="flex items-baseline justify-between gap-2">
                  <span className="text-[13px] font-medium">{ACTION[e.action] ?? e.action.replaceAll("_", " ")}</span>
                  <span className="whitespace-nowrap text-[11px] tabular-nums text-[var(--ink-3)]">{e.ts.slice(11, 19)}</span>
                </div>
                <div className="truncate text-[11px] text-[var(--ink-2)]">{e.actor}{e.entity_id ? ` · ${ENTITY[e.entity] ? ENTITY[e.entity] + " " : ""}${e.entity_id}` : ""}</div>
              </li>
            ))}
          </ol>
        </section>
      </div>
    </div>
  );
}

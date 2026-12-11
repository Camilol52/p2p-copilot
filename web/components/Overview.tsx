"use client";
import { useEffect, useState } from "react";

import { ChartCard, Columns, HBar } from "@/components/charts";
import { fmtNum, fmtUSD, get } from "@/lib/api";
import { Lang, t } from "@/lib/i18n";

type OverviewT = {
  invoices: number; invoices_with_exceptions: number; money_at_risk_usd: number; spend_ytd_usd: number;
  draft_pos: number; open_pos: number;
};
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

function Stat({ label, value, sub, tone }: { label: string; value: string; sub?: string; tone?: "critical" }) {
  return (
    <div className="card p-5">
      <div className="text-xs text-[var(--ink-2)]">{label}</div>
      <div className="mt-1 text-2xl font-semibold tracking-tight" style={tone ? { color: "var(--critical)" } : undefined}>{value}</div>
      {sub && <div className="mt-1 text-xs text-[var(--ink-2)]">{sub}</div>}
    </div>
  );
}

function pctTone(v: number, good: number, warn: number) {
  const c = v >= good ? "var(--good)" : v >= warn ? "var(--warning)" : "var(--critical)";
  const label = v >= good ? "ok" : v >= warn ? "watch" : "low";
  return (
    <span className="inline-flex items-center gap-1.5 tabular-nums">
      <span className="dot" style={{ background: c }} aria-hidden />
      {(v * 100).toFixed(1)}%<span className="sr-only">{label}</span>
    </span>
  );
}

export default function Overview({ lang }: { lang: Lang }) {
  const [o, setO] = useState<OverviewT | null>(null);
  const [spend, setSpend] = useState<Spend[]>([]);
  const [months, setMonths] = useState<{ label: string; value: number }[]>([]);
  const [risk, setRisk] = useState<Risk[]>([]);
  const [cats, setCats] = useState<Cat[]>([]);
  const [perf, setPerf] = useState<Perf[]>([]);

  useEffect(() => {
    get<OverviewT>("/api/overview").then(setO);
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

  return (
    <div className="space-y-6">
      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        <Stat label={t("spendYtd", lang)} value={fmtUSD(o?.spend_ytd_usd)} sub={`${fmtNum(o?.invoices)} invoices`} />
        <Stat label={t("atRisk", lang)} value={fmtUSD(o?.money_at_risk_usd)} tone="critical" sub="open three-way-match exceptions" />
        <Stat label={t("withExceptions", lang)} value={fmtNum(o?.invoices_with_exceptions)}
          sub={o ? `${((o.invoices_with_exceptions / o.invoices) * 100).toFixed(1)}% of invoices` : ""} />
        <Stat label={t("openPos", lang)} value={fmtNum(o?.open_pos)} sub={`${fmtNum(o?.draft_pos)} ${t("draftPos", lang)}`} />
      </div>

      <div className="grid gap-6 lg:grid-cols-2">
        <ChartCard title={t("spendBySupplier", lang)}
          table={{ columns: ["Supplier", "Invoices", "Spend (USD)"], rows: spend.map((s) => [s.name, s.invoices, fmtNum(s.spend_usd, 2)]) }}>
          <HBar data={spend.map((s) => ({ label: s.name, value: s.spend_usd, note: `${s.invoices} invoices` }))} format={(v) => fmtUSD(v)} />
        </ChartCard>
        <ChartCard title={t("riskByType", lang)} subtitle="Duplicates dominate: the full invoice amount would be paid twice"
          table={{ columns: ["Type", "Count", "USD"], rows: risk.map((r) => [TYPE_LABEL[r.type] ?? r.type, r.n, fmtNum(r.money_at_risk_usd, 2)]) }}>
          <HBar data={risk.map((r) => ({ label: TYPE_LABEL[r.type] ?? r.type, value: r.money_at_risk_usd, note: `${r.n} exceptions` }))} format={(v) => fmtUSD(v)} />
        </ChartCard>
      </div>

      <ChartCard title={t("spendByMonth", lang)} subtitle="Invoice subtotals converted to USD; duplicates excluded"
        table={{ columns: ["Month", "Spend (USD)"], rows: months.map((m) => [m.label, fmtNum(m.value, 2)]) }}>
        <Columns data={months} format={(v) => fmtUSD(v)} />
      </ChartCard>

      <div className="grid gap-6 lg:grid-cols-2">
        <ChartCard title={t("marginByCat", lang)} subtitle="Revenue vs. contract cost of goods sold"
          table={{ columns: ["Category", "Revenue (USD)", "COGS (USD)", "Margin"], rows: cats.map((c) => [c.category, fmtNum(c.revenue_usd), fmtNum(c.cogs_usd), `${(c.gross_margin * 100).toFixed(1)}%`]) }}>
          <HBar data={[...cats].sort((a, b) => b.gross_margin - a.gross_margin).map((c) => ({ label: c.category, value: c.gross_margin * 100, note: `revenue ${fmtUSD(c.revenue_usd)}` }))}
            format={(v) => `${v.toFixed(1)}%`} />
        </ChartCard>
        <section className="card p-5">
          <h3 className="mb-3 text-sm font-semibold">{t("supplierPerf", lang)}</h3>
          <table className="data-table">
            <thead>
              <tr><th>Supplier</th><th>Lead time</th><th>On time</th><th>Fill rate</th><th>Clean invoices</th></tr>
            </thead>
            <tbody>
              {perf.map((p) => (
                <tr key={p.supplier}>
                  <td className="max-w-[12rem] truncate" title={p.name}>{p.name}</td>
                  <td>{p.lead_time_days} d</td>
                  <td>{pctTone(p.on_time_rate, 0.9, 0.85)}</td>
                  <td>{pctTone(p.fill_rate, 0.98, 0.95)}</td>
                  <td>{pctTone(p.invoice_accuracy, 0.9, 0.85)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <p className="mt-3 text-[11px] text-[var(--ink-2)]">● ok · ● watch · ● low — thresholds: on time 90% / 85%, fill 98% / 95%, clean invoices 90% / 85%.</p>
        </section>
      </div>
    </div>
  );
}

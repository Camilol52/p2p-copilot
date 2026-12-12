"use client";
// Reports to hand to someone else. The person chooses a topic, dates and filters, sees the result, and takes it as a
// PDF, an Excel file or a short text. Every figure arrives already computed and worded by the API, so the screen and
// the files always say the same.
import { useEffect, useState } from "react";

import { download, fmtPct, fmtShort, fmtTotal, get, post } from "@/lib/api";
import { Lang } from "@/lib/i18n";
import { getSettings } from "@/lib/settings";
import { play } from "@/lib/sound";
import { category, L, message } from "@/lib/translate";
import { getWorkspace, useWorkspace } from "@/lib/workspace";
import { Area, ChartCard, HBar } from "./charts";

type Kind = "executive" | "profit" | "spend" | "invoices" | "suppliers" | "stock";
type Filter = "site" | "supplier" | "category";
type Options = { suppliers: { code: string; name: string }[]; categories: string[]; filters: Record<Kind, Filter[]>; first_day: string; today: string };
export type Report = {
  currency: string;
  title: string; period: string; filters: string[]; headline: string; empty: boolean; notes: string[];
  kpis: { label: string; text: string; delta: { text: string; good: boolean } | null }[];
  charts: { type: "area" | "bar"; title: string; unit: "usd" | "pct"; data: { label: string; value: number }[] }[];
  tables: { title: string; columns: { label: string; kind: string }[]; text: string[][]; total_text: string[] | null }[];
};
type Choice = { kind: Kind; start: string; end: string; site: string; supplier: string; category: string };

const TOPICS: { id: Kind; name: [string, string]; about: [string, string]; icon: string }[] = [
  { id: "executive", name: ["Executive summary", "Resumen ejecutivo"], about: ["One page for your manager", "Lo esencial para tu jefe"], icon: "M4 5h16v11H4V5Zm5 15h6M12 16v4M8 12l3-3 2 2 3-3" },
  { id: "profit", name: ["Sales and profit", "Ventas y ganancias"], about: ["What was sold and earned", "Cuánto se vendió y se ganó"], icon: "M4 19h16M6 15l4-5 3 3 5-7M14 6h4v4" },
  { id: "spend", name: ["Purchases", "Compras"], about: ["Where the money went", "En qué se fue el dinero"], icon: "M4 5h2l2 10h9l2-7H7M9 19.5h.01M16 19.5h.01" },
  { id: "invoices", name: ["Invoice control", "Control de facturas"], about: ["Wrong charges found", "Cobros errados detectados"], icon: "M12 3l7 3v5c0 5-3 8-7 10-4-2-7-5-7-10V6l7-3Zm-3 9 2 2 4-4" },
  { id: "suppliers", name: ["Supplier scorecard", "Calificación de proveedores"], about: ["To negotiate with facts", "Para negociar con datos"], icon: "M12 4l2.3 4.9 5.2.7-3.8 3.7.9 5.3L12 16l-4.6 2.6.9-5.3-3.8-3.7 5.2-.7L12 4Z" },
  { id: "stock", name: ["Stock and what to buy", "Inventario y qué comprar"], about: ["What may run out today", "Qué puede agotarse hoy"], icon: "M12 3l8 4v10l-8 4-8-4V7l8-4Zm0 9 8-5M12 12 4 7M12 12v9" },
];

// "YYYY-MM-DD" arithmetic in UTC, so a date never moves by one because of the time zone.
const iso = (y: number, m: number, d: number) => new Date(Date.UTC(y, m, d)).toISOString().slice(0, 10);
function presets(today: string, lang: Lang): { name: string; start: string; end: string }[] {
  const [y, m, d] = today.split("-").map(Number);
  return [
    { name: L(lang, "This month", "Este mes"), start: iso(y, m - 1, 1), end: today },
    { name: L(lang, "Last month", "Mes pasado"), start: iso(y, m - 2, 1), end: iso(y, m - 1, 0) },
    { name: L(lang, "Last 90 days", "Últimos 90 días"), start: iso(y, m - 1, d - 89), end: today },
    { name: L(lang, "January to July", "Enero a julio"), start: iso(y, 0, 1), end: iso(y, 7, 0) },
    { name: L(lang, "This year", "Este año"), start: iso(y, 0, 1), end: today },
    { name: L(lang, "Last year", "Año pasado"), start: iso(y - 1, 0, 1), end: iso(y - 1, 12, 0) },
  ];
}

// The last choice survives moving to another tab.
let remembered: { of: string; choice: Choice } | null = null;
/** Starts on the current year, and again whenever another company is on screen. */
function initial(): Choice {
  const { active, today } = getWorkspace();
  const of = `${active}${today}`;
  remembered ??= { of, choice: { kind: "executive", start: "", end: "", site: "", supplier: "", category: "" } };
  if (remembered.of === of && remembered.choice.start) return remembered.choice;
  return { kind: remembered.choice.kind, start: `${today.slice(0, 4)}-01-01`, end: today, site: "", supplier: "", category: "" };
}

export default function Reports({ lang }: { lang: Lang }) {
  const { active, today, sites, company: own } = useWorkspace();
  const [opts, setOpts] = useState<Options | null>(null);
  const [c, setChoice] = useState<Choice>(initial);
  const [got, setGot] = useState<{ key: string; report: Report } | null>(null);
  const [error, setError] = useState<{ key: string; text: string } | null>(null);
  const [busy, setBusy] = useState("");
  const [note, setNote] = useState("");

  useEffect(() => { get<Options>("/api/reports/options").then(setOpts).catch(() => {}); }, []);

  useEffect(() => { remembered = { of: `${active}${today}`, choice: c }; }, [c, active, today]);

  const uses = (f: Filter) => opts?.filters[c.kind].includes(f) ?? false;
  const body = {
    kind: c.kind, start: c.start, end: c.end, lang,
    site: (uses("site") && c.site) || null, supplier: (uses("supplier") && c.supplier) || null, category: (uses("category") && c.category) || null,
  };
  const key = JSON.stringify(body);
  const ready = !!opts && !!c.start && !!c.end;
  const badDates = ready && c.start > c.end;

  useEffect(() => {
    if (!ready || badDates) return;
    let alive = true;
    // Waits a moment so typing a date does not ask for half-written ones.
    const timer = window.setTimeout(() => {
      post<Report>("/api/reports", JSON.parse(key))
        .then((report) => { if (alive) { setGot({ key, report }); play(report.empty ? "notify" : "rise"); } })
        .catch((e) => { if (alive) setError({ key, text: message(String(e), lang) }); });
    }, 250);
    return () => { alive = false; window.clearTimeout(timer); };
  }, [key, ready, badDates, lang]);

  const choose = (patch: Partial<Choice>) => { setChoice((x) => ({ ...x, ...patch })); setNote(""); };
  const r = got?.report ?? null;
  const failed = error?.key === key ? error.text : "";
  const fresh = got?.key === key;

  const save = async (format: "pdf" | "xlsx") => {
    if (!r) return;
    setBusy(format);
    setNote("");
    const { name, company: typed } = getSettings();
    const company = active === "own" ? own : typed;
    const when = c.kind === "stock" ? opts!.today : `${c.start}_${c.end}`;
    const file = `${r.title} ${when}.${format}`;
    try {
      await download("/api/reports/file", { ...body, format, company, author: name.trim() }, file);
      play("success");
      setNote(L(lang, `Saved in your downloads: ${file}`, `Guardado en tus descargas: ${file}`));
    } catch (e) {
      play("error");
      setNote(message(String(e), lang));
    } finally { setBusy(""); }
  };
  const copy = async () => {
    if (!r) return;
    const text = [`${r.title} (${[r.period, ...r.filters].join(", ")})`, "", r.headline, "",
      ...r.kpis.map((k) => `• ${k.label}: ${k.text}${k.delta ? ` (${k.delta.text} ${L(lang, "vs last year", "frente al año anterior")})` : ""}`)].join("\n");
    try {
      await navigator.clipboard.writeText(text);
      play("success");
      setNote(L(lang, "Summary copied. Paste it in an email or a chat.", "Resumen copiado. Pégalo en un correo o un chat."));
    } catch {
      play("error");
      setNote(L(lang, "The browser did not allow copying.", "El navegador no permitió copiar."));
    }
  };

  return (
    <div className="space-y-5">
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-3 2xl:grid-cols-6" role="group" aria-label={L(lang, "Topic", "Tema")}>
        {TOPICS.map((x) => (
          <button key={x.id} aria-pressed={c.kind === x.id} onClick={() => choose({ kind: x.id })}
            className={`card p-4 text-left transition-transform hover:-translate-y-0.5 ${c.kind === x.id ? "!border-[var(--accent)] ring-1 ring-[var(--accent)]" : ""}`}>
            <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke={c.kind === x.id ? "var(--accent)" : "var(--ink-2)"} strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden><path d={x.icon} /></svg>
            <div className="mt-2.5 text-[13.5px] font-semibold leading-tight">{L(lang, ...x.name)}</div>
            <div className="mt-1 text-xs leading-snug text-[var(--ink-2)]">{L(lang, ...x.about)}</div>
          </button>
        ))}
      </div>

      <section className="card space-y-4 p-5">
        {c.kind !== "stock" && (
          <div className="flex flex-wrap items-center gap-2">
            {opts && presets(opts.today, lang).map((p) => {
              const on = p.start === c.start && p.end === c.end;
              return <button key={p.name} aria-pressed={on} onClick={() => choose({ start: p.start, end: p.end })} className={`chip !px-3 !py-1.5 ${on ? "!bg-[var(--accent)] !text-white" : ""}`}>{p.name}</button>;
            })}
          </div>
        )}
        <div className="flex flex-wrap items-end gap-3">
          {c.kind !== "stock" && (["start", "end"] as const).map((k) => (
            <label key={k} className="text-xs text-[var(--ink-2)]">
              <span className="mb-1 block">{k === "start" ? L(lang, "From", "Desde") : L(lang, "To", "Hasta")}</span>
              <input type="date" className="field !py-2 !text-[13px]" value={c[k]} min={opts?.first_day} max={opts ? `${opts.today.slice(0, 4)}-12-31` : undefined} onChange={(e) => choose({ [k]: e.target.value })} />
            </label>
          ))}
          {uses("site") && (
            <label className="text-xs text-[var(--ink-2)]"><span className="mb-1 block">{L(lang, "Site", "Sede")}</span>
              <select className="field !py-2 !text-[13px]" value={c.site} onChange={(e) => choose({ site: e.target.value })}>
                <option value="">{L(lang, "All sites", "Todas las sedes")}</option>
                {sites.map((s) => <option key={s.code} value={s.code}>{s[lang]}</option>)}
              </select></label>
          )}
          {uses("supplier") && (
            <label className="text-xs text-[var(--ink-2)]"><span className="mb-1 block">{L(lang, "Supplier", "Proveedor")}</span>
              <select className="field !py-2 !text-[13px]" value={c.supplier} onChange={(e) => choose({ supplier: e.target.value })}>
                <option value="">{L(lang, "All suppliers", "Todos los proveedores")}</option>
                {opts!.suppliers.map((s) => <option key={s.code} value={s.code}>{s.name}</option>)}
              </select></label>
          )}
          {uses("category") && (
            <label className="text-xs text-[var(--ink-2)]"><span className="mb-1 block">{L(lang, "Category", "Categoría")}</span>
              <select className="field !py-2 !text-[13px]" value={c.category} onChange={(e) => choose({ category: e.target.value })}>
                <option value="">{L(lang, "All categories", "Todas las categorías")}</option>
                {opts!.categories.map((x) => <option key={x} value={x}>{category(x, lang)}</option>)}
              </select></label>
          )}
          <div className="ml-auto flex flex-wrap gap-2">
            <button className="btn" data-sound="none" disabled={!fresh || r?.empty} onClick={copy}>{L(lang, "Copy summary", "Copiar resumen")}</button>
            <button className="btn" disabled={!fresh || r?.empty || !!busy} onClick={() => save("xlsx")}>{busy === "xlsx" ? L(lang, "Creating…", "Creando…") : "Excel"}</button>
            <button className="btn btn-primary" disabled={!fresh || r?.empty || !!busy} onClick={() => save("pdf")}>{busy === "pdf" ? L(lang, "Creating…", "Creando…") : L(lang, "Download PDF", "Descargar PDF")}</button>
          </div>
        </div>
        <p role="status" className="text-xs text-[var(--ink-2)] empty:hidden">
          {badDates ? L(lang, "The start date is after the end date.", "La fecha inicial es posterior a la final.") : failed || note}
        </p>
      </section>

      {r && (
        <div className={`space-y-5 transition-opacity duration-200 ${fresh ? "" : "opacity-40"}`} aria-busy={!fresh && !failed}>
          <ReportView r={r} lang={lang} id={got!.key} />
        </div>
      )}
      {!r && !failed && !badDates && <p className="px-2 text-sm text-[var(--ink-2)]">{L(lang, "Preparing the report…", "Preparando el reporte…")}</p>}
    </div>
  );
}

/** One report on screen. The summary of a person's own company uses it too. */
export function ReportView({ r, lang, id }: { r: Report; lang: Lang; id: string }) {
  return (
    <div className="space-y-5">
      <section className="card p-6">
        <div className="eyebrow">{[r.period, ...r.filters].join(" · ")}</div>
        <h2 className="mt-1 text-xl font-bold tracking-tight">{r.title}</h2>
        <p className="mt-2 max-w-[75ch] text-[15px] leading-relaxed">{r.headline.replace(/ %|([A-Z]{3}) (?=\d)/g, (m) => m.replace(" ", "\u00a0"))}</p>
        {!r.empty && (
          <div className={`mt-5 grid grid-cols-2 gap-x-6 gap-y-5 ${r.kpis.length === 4 ? "lg:grid-cols-4" : "lg:grid-cols-3"}`}>
            {r.kpis.map((k) => (
              <div key={k.label}>
                <div className="text-xs text-[var(--ink-2)]">{k.label}</div>
                <div className="mt-0.5 text-[22px] font-semibold tracking-tight tabular-nums">{k.text}</div>
                {k.delta && <div className={`text-xs font-medium ${k.delta.good ? "text-[var(--good-text)]" : "text-[var(--critical)]"}`}>{k.delta.text} {L(lang, "vs last year", "frente al año anterior")}</div>}
              </div>
            ))}
          </div>
        )}
      </section>
      {!r.empty && (
        <div className={`grid grid-cols-1 gap-5 ${r.charts.length > 1 ? "xl:grid-cols-2" : ""}`}>
          {r.charts.map((x) => {
            const f = (v: number) => (x.unit === "pct" ? fmtPct(v) : fmtTotal(v));
            return (
              <ChartCard key={`${id}${x.title}`} title={x.title} table={{ columns: ["", x.unit === "pct" ? "%" : r.currency], rows: x.data.map((d) => [d.label, f(d.value)]) }}>
                {x.type === "area" && x.data.length > 1 ? <Area data={x.data} format={f} tick={fmtShort} height={250} /> : <HBar data={x.data} format={f} labelWidth="13rem" />}
              </ChartCard>
            );
          })}
        </div>
      )}
      {!r.empty && r.tables.map((x) => (
        <section key={x.title} className="card p-6">
          <h3 className="mb-3 text-[15px] font-semibold tracking-tight">{x.title}</h3>
          <div className="max-h-96 overflow-auto">
            <table className="data-table">
              <thead><tr>{x.columns.map((h) => <th key={h.label} className={h.kind === "text" ? "" : "!text-right"}>{h.label}</th>)}</tr></thead>
              <tbody>
                {x.text.map((row, i) => <tr key={i}>{row.map((v, j) => <td key={j} className={x.columns[j].kind === "text" ? "" : "text-right"}>{v}</td>)}</tr>)}
                {x.total_text && <tr className="font-semibold">{x.total_text.map((v, j) => <td key={j} className={x.columns[j].kind === "text" ? "" : "text-right"}>{v}</td>)}</tr>}
              </tbody>
            </table>
          </div>
        </section>
      ))}
      {r.notes.length > 0 && (
        <div className="space-y-1 px-2 text-xs leading-relaxed text-[var(--ink-2)]">{r.notes.map((n) => <p key={n}>{n}</p>)}</div>
      )}
    </div>
  );
}

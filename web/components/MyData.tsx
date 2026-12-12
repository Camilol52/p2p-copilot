"use client";
// The person's own company: download the template, fill it in, upload it, and from then on every screen uses it.
import { useState } from "react";

import { API, ApiProblems, fmtNum, get, post, upload } from "@/lib/api";
import { Key, Lang } from "@/lib/i18n";
import { play } from "@/lib/sound";
import { L, message } from "@/lib/translate";
import { setWorkspace, useWorkspace, Workspace } from "@/lib/workspace";

type Loaded = {
  company: string; first: string; today: string;
  counts: { sales_rows: number; products: number; sites: number; suppliers: number; orders: number; stock: number };
  notes: { en: string; es: string }[];
};

export default function MyData({ lang, onOpen }: { lang: Lang; onOpen: (k: Key) => void }) {
  const ws = useWorkspace();
  const [name, setName] = useState(ws.own?.company ?? "");
  const [currency, setCurrency] = useState(ws.own?.currency ?? "COP");
  const [rate, setRate] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [drag, setDrag] = useState(false);
  const [busy, setBusy] = useState("");
  const [done, setDone] = useState<Loaded | null>(null);
  const [problems, setProblems] = useState<string[]>([]);
  const [confirm, setConfirm] = useState(false);

  const day = (d: string) => new Date(`${d}T12:00:00`).toLocaleDateString(lang === "es" ? "es-CO" : "en-US", { day: "numeric", month: "long", year: "numeric" });
  const usual = ws.per_usd[currency] ?? 1;
  const perUsd = currency === "USD" ? 1 : rate ? Number(rate) : usual;

  const refresh = async () => setWorkspace(await get<Workspace>("/api/workspace"));
  const fail = (e: unknown) => {
    setProblems(e instanceof ApiProblems ? e.problems.map((p) => p[lang]) : [message(String(e), lang)]);
    play("error");
  };
  const pick = (f: File | undefined) => { if (f && !busy) { setFile(f); setDone(null); setProblems([]); } };
  const load = async () => {
    if (!file || busy) return;
    setBusy("load");
    setProblems([]);
    setDone(null);
    try {
      setDone(await upload<Loaded>("/api/company/import", file, { name: name.trim(), currency, per_usd: String(perUsd) }));
      setFile(null);
      play("success");
      await refresh();
    } catch (e) { fail(e); } finally { setBusy(""); }
  };
  const change = async (path: string, body: unknown) => {
    setBusy(path);
    setProblems([]);
    setDone(null);
    try {
      await post(path, body);
      play("notify");
      await refresh();
    } catch (e) { fail(e); } finally { setBusy(""); setConfirm(false); }
  };

  const sheets: [string, string][] = [
    [L(lang, "Sales (required)", "Ventas (obligatoria)"), L(lang, "Date, product, quantity, total sale and unit cost. Gives you profit, reports and the sales forecast.", "Fecha, producto, cantidad, venta total y costo unitario. Con esto salen las ganancias, los reportes y el pronóstico de ventas.")],
    [L(lang, "Inventory", "Inventario"), L(lang, "What you have today. Shows what may run out and what to buy.", "Lo que tienes hoy. Muestra qué se puede agotar y qué comprar.")],
    [L(lang, "Suppliers", "Proveedores"), L(lang, "Tax ID and delivery days. Needed to check invoices.", "NIT y días de entrega. Hace falta para revisar facturas.")],
    [L(lang, "Orders", "Órdenes"), L(lang, "What you ordered and received. Invoices are compared against it.", "Lo que pediste y recibiste. Contra esto se comparan las facturas.")],
  ];

  return (
    <div className="space-y-6">
      <section className="grid gap-4 sm:grid-cols-2" aria-label={L(lang, "Company on screen", "Empresa en pantalla")}>
        {(["demo", "own"] as const).map((k) => {
          const on = ws.active === k;
          const empty = k === "own" && !ws.own;
          return (
            <button key={k} aria-pressed={on} disabled={empty || !!busy} onClick={() => !on && change("/api/workspace", { name: k })}
              className={`card p-5 text-left transition-transform ${empty ? "" : "hover:-translate-y-0.5"} ${on ? "!border-[var(--accent)] ring-1 ring-[var(--accent)]" : ""}`}>
              <div className="flex items-center justify-between gap-3">
                <span className="truncate text-[15px] font-semibold">{k === "demo" ? L(lang, "Demo company", "Empresa de ejemplo") : ws.own?.company ?? L(lang, "My company", "Mi empresa")}</span>
                {on && <span className="badge shrink-0"><span className="dot" style={{ background: "var(--good)" }} />{L(lang, "On screen", "En pantalla")}</span>}
              </div>
              <p className="mt-1 text-xs leading-relaxed text-[var(--ink-2)]">
                {k === "demo" ? L(lang, "Andina Home Retail, an invented store with 3 sites, invoices and contracts. Good for looking around.", "Andina Home Retail, una tienda inventada con 3 sedes, facturas y contratos. Sirve para explorar.")
                  : ws.own ? L(lang, `Sales from ${day(ws.own.first!)} to ${day(ws.own.today)}, in ${ws.own.currency}.`, `Ventas del ${day(ws.own.first!)} al ${day(ws.own.today)}, en ${ws.own.currency}.`)
                    : L(lang, "Empty. Upload an Excel file below to fill it.", "Vacía. Sube un Excel aquí abajo para llenarla.")}
              </p>
            </button>
          );
        })}
      </section>

      <div className="grid items-start gap-6 lg:grid-cols-[1.25fr_1fr]">
        <section className="card p-6">
          <h3 className="text-[15px] font-semibold tracking-tight">{ws.own ? L(lang, "Replace my company's data", "Reemplazar los datos de mi empresa") : L(lang, "Try it with your company", "Pruébala con tu empresa")}</h3>
          <ol className="mt-4 space-y-5 text-sm">
            <li>
              <div className="font-medium">1. {L(lang, "Download the template", "Descarga la plantilla")}</div>
              <p className="mb-2 mt-0.5 text-xs leading-relaxed text-[var(--ink-2)]">{L(lang, "It comes with an invented coffee shop. Upload it as it is to see how it works, or replace the rows with yours.", "Viene con una tienda de café inventada. Súbela así para ver cómo funciona, o cambia las filas por las tuyas.")}</p>
              <a className="btn inline-block" href={`${API}/api/company/template?lang=${lang}`} download>{L(lang, "Download Excel template", "Descargar plantilla de Excel")}</a>
            </li>
            <li>
              <div className="font-medium">2. {L(lang, "About the company", "Datos de la empresa")}</div>
              <div className="mt-2 flex flex-wrap gap-3">
                <label className="min-w-[12rem] flex-1 text-xs text-[var(--ink-2)]"><span className="mb-1 block">{L(lang, "Name", "Nombre")}</span>
                  <input className="field w-full !py-2" maxLength={40} value={name} placeholder={L(lang, "My company", "Mi empresa")} onChange={(e) => setName(e.target.value)} /></label>
                <label className="text-xs text-[var(--ink-2)]"><span className="mb-1 block">{L(lang, "Currency of the file", "Moneda del archivo")}</span>
                  <select className="field !py-2" value={currency} onChange={(e) => { setCurrency(e.target.value); setRate(""); }}>
                    {ws.currencies.map((x) => <option key={x}>{x}</option>)}
                  </select></label>
                {currency !== "USD" && (
                  <label className="text-xs text-[var(--ink-2)]"><span className="mb-1 block">{L(lang, "One dollar is worth", "Un dólar vale")}</span>
                    <input className="field w-32 !py-2" type="number" min="0.01" step="any" value={rate} placeholder={String(Number(usual.toFixed(2)))} onChange={(e) => setRate(e.target.value)} /></label>
                )}
              </div>
            </li>
            <li>
              <div className="font-medium">3. {L(lang, "Upload the file", "Sube el archivo")}</div>
              <label onDragOver={(e) => { e.preventDefault(); setDrag(true); }} onDragLeave={() => setDrag(false)}
                onDrop={(e) => { e.preventDefault(); setDrag(false); pick(e.dataTransfer.files[0]); }}
                className={`mt-2 flex cursor-pointer flex-col items-center justify-center rounded-xl border border-dashed p-6 text-center text-xs text-[var(--ink-2)] transition ${drag ? "border-[var(--accent)]" : "border-[var(--axis)]"}`}>
                <input type="file" accept=".xlsx,.csv" className="sr-only" disabled={!!busy} onChange={(e) => { pick(e.target.files?.[0]); e.target.value = ""; }} />
                {file ? <span className="text-sm font-medium text-[var(--ink)]">{file.name}</span> : L(lang, "Drop the Excel or CSV file here, or click to choose it", "Arrastra aquí el Excel o CSV, o haz clic para elegirlo")}
              </label>
              <button className="btn btn-primary mt-3 w-full" data-sound="send" disabled={!file || !!busy || !(perUsd > 0)} onClick={load}>
                {busy === "load" ? L(lang, "Checking and loading…", "Revisando y cargando…") : L(lang, "Load my company", "Cargar mi empresa")}</button>
            </li>
          </ol>
          {problems.length > 0 && (
            <div role="alert" className="mt-5 rounded-xl border border-[var(--hairline)] p-4 text-sm">
              <div className="mb-2 flex items-center gap-2 font-medium"><span className="dot shrink-0" style={{ background: "var(--critical)" }} />{L(lang, "Nothing was changed. Fix this and try again:", "No se cambió nada. Corrige esto e inténtalo de nuevo:")}</div>
              <ul className="max-h-60 space-y-1 overflow-auto text-xs leading-relaxed text-[var(--ink-2)]">{problems.map((p) => <li key={p}>{p}</li>)}</ul>
            </div>
          )}
          {done && (
            <div role="status" className="mt-5 rounded-xl border border-[var(--hairline)] p-4 text-sm">
              <div className="flex items-center gap-2 font-medium"><span className="dot shrink-0" style={{ background: "var(--good)" }} />{L(lang, `Loaded: ${done.company}`, `Cargada: ${done.company}`)}</div>
              <p className="mt-1 text-xs leading-relaxed text-[var(--ink-2)]">
                {L(lang, `Products: ${fmtNum(done.counts.products)}. Sites: ${done.counts.sites}. Suppliers: ${done.counts.suppliers}. Orders: ${fmtNum(done.counts.orders)}. Sales from ${day(done.first)} to ${day(done.today)}.`,
                  `Productos: ${fmtNum(done.counts.products)}. Sedes: ${done.counts.sites}. Proveedores: ${done.counts.suppliers}. Órdenes: ${fmtNum(done.counts.orders)}. Ventas del ${day(done.first)} al ${day(done.today)}.`)}
              </p>
              {done.notes.length > 0 && <ul className="mt-2 space-y-1 text-xs leading-relaxed text-[var(--ink-2)]">{done.notes.map((n) => <li key={n.en}>• {n[lang]}</li>)}</ul>}
              <div className="mt-3 flex flex-wrap gap-2">
                <button className="btn btn-primary" onClick={() => onOpen("overview")}>{L(lang, "See the summary", "Ver el resumen")}</button>
                <button className="btn" onClick={() => onOpen("reports")}>{L(lang, "Make a report", "Hacer un reporte")}</button>
                <button className="btn" onClick={() => onOpen("copilot")}>{L(lang, "Ask the copilot", "Preguntarle al copiloto")}</button>
              </div>
            </div>
          )}
        </section>

        <section className="card p-6 text-sm">
          <h3 className="text-[15px] font-semibold tracking-tight">{L(lang, "What the file needs", "Qué debe traer el archivo")}</h3>
          <dl className="mt-3 space-y-3 text-xs leading-relaxed">
            {sheets.map(([a, b]) => <div key={a}><dt className="font-semibold">{a}</dt><dd className="text-[var(--ink-2)]">{b}</dd></div>)}
          </dl>
          <p className="mt-4 text-xs leading-relaxed text-[var(--ink-2)]">{L(lang, "The file stays on this computer and is kept apart from the demo. Contracts go in the Contracts screen, as PDF.", "El archivo se queda en este computador y separado del ejemplo. Los contratos van en la pantalla Contratos, en PDF.")}</p>
          {ws.own && (
            <div className="mt-5 border-t border-[var(--hairline)] pt-4">
              {!confirm ? <button className="btn" disabled={!!busy} onClick={() => setConfirm(true)}>{L(lang, "Delete my company", "Borrar mi empresa")}</button> : (
                <>
                  <p className="mb-2 text-xs">{L(lang, `This deletes ${ws.own.company} from the app, with its invoices and contracts. It cannot be undone.`, `Esto borra ${ws.own.company} de la app, con sus facturas y contratos. No se puede deshacer.`)}</p>
                  <div className="flex gap-2">
                    <button className="btn btn-danger" disabled={!!busy} onClick={() => change("/api/company/delete", {})}>{L(lang, "Yes, delete", "Sí, borrar")}</button>
                    <button className="btn" disabled={!!busy} onClick={() => setConfirm(false)}>{L(lang, "Cancel", "Cancelar")}</button>
                  </div>
                </>
              )}
            </div>
          )}
        </section>
      </div>
    </div>
  );
}

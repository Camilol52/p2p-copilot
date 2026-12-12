"use client";
import { useCallback, useEffect, useState } from "react";

import { fmtMoney, fmtTotal, get, post, upload } from "@/lib/api";
import { Lang, t } from "@/lib/i18n";
import { play } from "@/lib/sound";
import { L, message, statusName } from "@/lib/translate";
import { useWorkspace } from "@/lib/workspace";

type InboxItem = { file: string; name: string; supplier: string; format: string; ingested: boolean };
type Exc = {
  exception_id: number; invoice_number: string; supplier: string; supplier_name: string; type: string; severity: string;
  expected: string | null; actual: string | null; currency: string; amount_impact: number | null; impact_usd: number | null; message: string;
};
type Inv = { invoice_id: number; invoice_number: string; supplier_name: string; po_number: string; issue_date: string; currency: string; total: number; status: string; source_format: string; extraction: string; open_exceptions: number };
type IngestResult = { file: string; result: string; invoice_number?: string; extraction?: string; exceptions?: { type: string; message: string }[]; issues?: string[]; llm_seconds?: number; reason?: string };

const SEV: Record<string, string> = { high: "var(--critical)", medium: "var(--serious)", low: "var(--warning)" };
const STATUS: Record<string, string> = {
  matched: "var(--good)", exception: "var(--critical)", needs_review: "var(--warning)", rejected: "var(--critical)",
};

function Status({ s, lang }: { s: string; lang: Lang }) {
  return <span className="badge"><span className="dot" style={{ background: STATUS[s] ?? "var(--axis)" }} />{s === "rejected" ? L(lang, "Not accepted", "No aceptada") : statusName(s, lang)}</span>;
}
// The outcome of reading an invoice has its own sound: clean, with problems, or refused.
const outcome = (r: IngestResult) => play(r.result === "matched" ? "success" : r.result === "already_ingested" ? "notify" : "error");

export default function Invoices({ lang, active }: { lang: Lang; active: boolean }) {
  const own = useWorkspace().active === "own";
  const [inbox, setInbox] = useState<InboxItem[]>([]);
  const [busy, setBusy] = useState<string | null>(null);
  const [results, setResults] = useState<IngestResult[]>([]);
  const [exc, setExc] = useState<Exc[]>([]);
  const [invs, setInvs] = useState<Inv[]>([]);
  const [drag, setDrag] = useState(false);

  const load = useCallback(() => {
    get<InboxItem[]>("/api/inbox").then(setInbox);
    get<Exc[]>("/api/exceptions").then(setExc);
    get<Inv[]>("/api/invoices?limit=40").then(setInvs);
  }, []);
  useEffect(() => { if (active) load(); }, [load, active]);

  const ingest = async (item: InboxItem) => {
    setBusy(item.file);
    try {
      const r = await post<IngestResult>("/api/inbox/ingest", { file: item.file });
      setResults((x) => [r, ...x]);
      outcome(r);
    } catch (e) {
      setResults((x) => [{ file: item.name, result: "rejected", reason: String(e) }, ...x]);
      play("error");
    } finally {
      setBusy(null);
      load();
    }
  };

  const onFiles = async (files: FileList | null) => {
    if (!files?.length || busy) return;
    for (const f of Array.from(files)) {
      setBusy(f.name);
      try {
        const r = await upload<IngestResult>("/api/invoices/upload", f);
        setResults((x) => [r, ...x]);
        outcome(r);
      } catch (e) {
        setResults((x) => [{ file: f.name, result: "rejected", reason: String(e) }, ...x]);
        play("error");
      }
    }
    setBusy(null);
    load();
  };

  const resolve = async (id: number, status: "resolved" | "dismissed") => {
    try {
      await post(`/api/exceptions/${id}/resolve`, { status, note: "" });
      play(status === "resolved" ? "success" : "off");
    } catch { play("error"); }
    load();
  };

  const pending = inbox.filter((i) => !i.ingested);

  return (
    <div className="space-y-6">
      <div className="grid gap-6 lg:grid-cols-[1.2fr_1fr]">
        <section className="card p-5">
          <div className="mb-3 flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
            <h3 className="text-sm font-semibold">{own ? L(lang, "Check an invoice", "Revisar una factura") : t("inbox", lang)}</h3>
            <span className="text-xs text-[var(--ink-2)]">{!own && `${pending.length} `}{own ? L(lang, "XML reads instantly, PDF takes 30 to 90 s", "XML se lee al instante, PDF tarda de 30 a 90 s") : L(lang, "pending · XML reads instantly, PDF takes 30 to 90 s", "pendientes · XML se lee al instante, PDF tarda de 30 a 90 s")}</span>
          </div>
          {own && <p className="text-xs leading-relaxed text-[var(--ink-2)]">{L(lang, "Each invoice is compared with the Orders and Suppliers sheets of your file: same supplier (tax ID), same products, agreed price and received quantity. Whatever does not match is explained.", "Cada factura se compara con las hojas Órdenes y Proveedores de tu archivo: mismo proveedor (NIT), mismos productos, precio pactado y cantidad recibida. Lo que no cuadre se explica.")}</p>}
          <div hidden={own} className="max-h-80 overflow-auto">
            <table className="data-table">
              <thead><tr><th>{L(lang, "File", "Archivo")}</th><th>{L(lang, "Supplier", "Proveedor")}</th><th>{L(lang, "Format", "Formato")}</th><th></th></tr></thead>
              <tbody>
                {inbox.map((i) => (
                  <tr key={i.file}>
                    <td className="font-mono text-[11px]">{i.name}</td>
                    <td>{i.supplier}</td>
                    <td><span className="badge">{i.format.toUpperCase()}</span></td>
                    <td className="text-right">
                      {i.ingested ? <span className="text-xs text-[var(--ink-2)]">{L(lang, "done", "lista")}</span> : (
                        <button className="btn" data-sound="send" disabled={!!busy} onClick={() => ingest(i)}>
                          {busy === i.file ? t("processing", lang) : t("process", lang)}
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <label
            onDragOver={(e) => { e.preventDefault(); setDrag(true); }}
            onDragLeave={() => setDrag(false)}
            onDrop={(e) => { e.preventDefault(); setDrag(false); onFiles(e.dataTransfer.files); }}
            className={`mt-4 flex cursor-pointer flex-col items-center justify-center rounded-xl border border-dashed p-5 text-xs text-[var(--ink-2)] transition ${drag ? "border-[var(--series-1)]" : "border-[var(--axis)]"}`}
          >
            <input type="file" accept=".xml,.pdf" multiple className="sr-only" disabled={!!busy} onChange={(e) => { onFiles(e.target.files); e.target.value = ""; }} />
            {busy && !inbox.some((i) => i.file === busy) ? `${t("processing", lang)} ${busy}` : `${t("uploadHint", lang)} · ${L(lang, "max", "máx.")} 10 MB`}
          </label>
        </section>

        <section className="card p-5">
          <h3 className="mb-3 text-sm font-semibold">{L(lang, "Processing results", "Resultados")}</h3>
          {results.length === 0 && <p className="text-xs text-[var(--ink-2)]">{L(lang, "Process an invoice to see here whether it matches the order and what was received.", "Procesa una factura para ver aquí si coincide con la orden y con lo recibido.")}</p>}
          <div className="space-y-3">
            {results.map((r, k) => (
              <div key={k} className="rounded-xl border border-[var(--hairline)] p-3 text-xs">
                <div className="flex items-center justify-between gap-2">
                  <span className="truncate font-mono">{r.invoice_number ?? r.file}</span>
                  <Status s={r.result} lang={lang} />
                </div>
                <div className="mt-1 text-[var(--ink-2)]">
                  {r.extraction === "llm" ? L(lang, `PDF read by the local AI in ${Math.round(r.llm_seconds ?? 0)} s, every figure checked against the document`, `PDF leído por la IA local en ${Math.round(r.llm_seconds ?? 0)} s, cada cifra revisada contra el documento`) : r.extraction === "deterministic" ? L(lang, "Electronic invoice read exactly (no AI needed)", "Factura electrónica leída con exactitud (sin IA)") : r.result === "already_ingested" ? L(lang, "This file was already processed. It is never registered twice.", "Este archivo ya se había procesado. Nunca se registra dos veces.") : message(r.reason, lang)}
                </div>
                {r.exceptions?.map((e, j) => <div key={j} className="mt-1">• {message(e.message, lang)}</div>)}
                {r.result === "needs_review" && r.issues?.map((e, j) => <div key={j} className="mt-1 text-[var(--ink-2)]">• {message(e, lang)}</div>)}
              </div>
            ))}
          </div>
        </section>
      </div>

      <section className="card p-5">
        <div className="mb-3 flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
          <h3 className="text-sm font-semibold">{t("openExceptions", lang)}</h3>
          <span className="text-xs text-[var(--ink-2)]">{exc.length} {L(lang, "open", "abiertas")} · {fmtTotal(exc.reduce((s, e) => s + (e.impact_usd ?? 0), 0))} {L(lang, "at risk", "en riesgo")}</span>
        </div>
        {exc.length === 0 && <p className="text-xs text-[var(--ink-2)]">{L(lang, "No invoice has problems waiting for a person.", "Ninguna factura tiene problemas por revisar.")}</p>}
        <div hidden={!exc.length} className="max-h-96 overflow-auto">
          <table className="data-table">
            <thead><tr><th>{L(lang, "Invoice", "Factura")}</th><th>{L(lang, "Supplier", "Proveedor")}</th><th>{L(lang, "Issue", "Problema")}</th><th>{L(lang, "Expected", "Esperado")}</th><th>{L(lang, "Invoiced", "Cobrado")}</th><th>{L(lang, "At risk", "En riesgo")}</th><th></th></tr></thead>
            <tbody>
              {exc.map((e) => (
                <tr key={e.exception_id}>
                  <td className="font-mono text-[11px]">{e.invoice_number}</td>
                  <td className="max-w-[10rem] truncate" title={e.supplier_name}>{e.supplier_name}</td>
                  <td className="max-w-[22rem]">
                    <span className="flex items-start gap-1.5"><span className="dot mt-1" style={{ background: SEV[e.severity] }} aria-label={e.severity} />{message(e.message, lang)}</span>
                  </td>
                  <td>{e.expected ? message(e.expected, lang) : "—"}</td>
                  <td>{e.actual ?? "—"}</td>
                  <td className="whitespace-nowrap">{fmtMoney(e.amount_impact, e.currency)}</td>
                  <td className="whitespace-nowrap text-right">
                    <button className="chip mr-1" data-sound="none" onClick={() => resolve(e.exception_id, "resolved")}>{t("resolve", lang)}</button>
                    <button className="chip" data-sound="none" onClick={() => resolve(e.exception_id, "dismissed")}>{t("dismiss", lang)}</button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <section className="card p-5">
        <h3 className="mb-3 text-sm font-semibold">{t("recent", lang)}</h3>
        {invs.length === 0 && <p className="text-xs text-[var(--ink-2)]">{L(lang, "No invoices yet. Upload one above.", "Aún no hay facturas. Sube una arriba.")}</p>}
        <div hidden={!invs.length} className="max-h-96 overflow-auto">
          <table className="data-table">
            <thead><tr><th>{L(lang, "Invoice", "Factura")}</th><th>{L(lang, "Supplier", "Proveedor")}</th><th>{L(lang, "PO", "Orden")}</th><th>{L(lang, "Date", "Fecha")}</th><th>Total</th><th>{L(lang, "Source", "Origen")}</th><th>{L(lang, "Status", "Estado")}</th></tr></thead>
            <tbody>
              {invs.map((i) => (
                <tr key={i.invoice_id}>
                  <td className="font-mono text-[11px]">{i.invoice_number}</td>
                  <td className="max-w-[12rem] truncate">{i.supplier_name}</td>
                  <td className="font-mono text-[11px]">{i.po_number}</td>
                  <td>{i.issue_date?.slice(0, 10)}</td>
                  <td className="whitespace-nowrap">{fmtMoney(i.total, i.currency)}</td>
                  <td>{i.source_format.replace("ubl_", "UBL ").toUpperCase()}</td>
                  <td><Status s={i.status} lang={lang} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}

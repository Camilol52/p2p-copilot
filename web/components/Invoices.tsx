"use client";
import { useCallback, useEffect, useState } from "react";

import { fmtMoney, fmtUSD, get, post, upload } from "@/lib/api";
import { Lang, t } from "@/lib/i18n";

type InboxItem = { file: string; name: string; supplier: string; format: string; ingested: boolean };
type Exc = {
  exception_id: number; invoice_number: string; supplier: string; supplier_name: string; type: string; severity: string;
  expected: string | null; actual: string | null; currency: string; amount_impact: number | null; impact_usd: number | null; message: string;
};
type Inv = { invoice_id: number; invoice_number: string; supplier_name: string; po_number: string; issue_date: string; currency: string; total: number; status: string; source_format: string; extraction: string; open_exceptions: number };
type IngestResult = { file: string; result: string; invoice_number?: string; extraction?: string; exceptions?: { type: string; message: string }[]; issues?: string[]; llm_seconds?: number; reason?: string };

const SEV: Record<string, string> = { high: "var(--critical)", medium: "var(--serious)", low: "var(--warning)" };
const STATUS: Record<string, [string, string]> = {
  matched: ["var(--good)", "Matched"], exception: ["var(--critical)", "Exception"], needs_review: ["var(--warning)", "Needs review"],
  already_ingested: ["var(--axis)", "Already ingested"], rejected: ["var(--critical)", "Rejected"],
};

function Status({ s }: { s: string }) {
  const [c, l] = STATUS[s] ?? ["var(--axis)", s];
  return <span className="badge"><span className="dot" style={{ background: c }} />{l}</span>;
}

export default function Invoices({ lang }: { lang: Lang }) {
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
  useEffect(() => { load(); }, [load]);

  const ingest = async (item: InboxItem) => {
    setBusy(item.file);
    try {
      const r = await post<IngestResult>("/api/inbox/ingest", { file: item.file });
      setResults((x) => [r, ...x]);
    } catch (e) {
      setResults((x) => [{ file: item.name, result: "rejected", reason: String(e) }, ...x]);
    } finally {
      setBusy(null);
      load();
    }
  };

  const onFiles = async (files: FileList | null) => {
    if (!files) return;
    for (const f of Array.from(files)) {
      setBusy(f.name);
      try {
        const r = await upload<IngestResult>("/api/invoices/upload", f);
        setResults((x) => [r, ...x]);
      } catch (e) {
        setResults((x) => [{ file: f.name, result: "rejected", reason: String(e) }, ...x]);
      }
    }
    setBusy(null);
    load();
  };

  const resolve = async (id: number, status: "resolved" | "dismissed") => {
    await post(`/api/exceptions/${id}/resolve`, { status, note: "" });
    load();
  };

  const pending = inbox.filter((i) => !i.ingested);

  return (
    <div className="space-y-6">
      <div className="grid gap-6 lg:grid-cols-[1.2fr_1fr]">
        <section className="card p-5">
          <div className="mb-3 flex items-center justify-between">
            <h3 className="text-sm font-semibold">{t("inbox", lang)}</h3>
            <span className="text-xs text-[var(--ink-2)]">{pending.length} pending · XML = exact parser · PDF = local LLM + verification</span>
          </div>
          <div className="max-h-80 overflow-auto">
            <table className="data-table">
              <thead><tr><th>File</th><th>Supplier</th><th>Format</th><th></th></tr></thead>
              <tbody>
                {inbox.map((i) => (
                  <tr key={i.file}>
                    <td className="font-mono text-[11px]">{i.name}</td>
                    <td>{i.supplier}</td>
                    <td><span className="badge">{i.format.toUpperCase()}</span></td>
                    <td className="text-right">
                      {i.ingested ? <span className="text-xs text-[var(--ink-2)]">done</span> : (
                        <button className="btn" disabled={!!busy} onClick={() => ingest(i)}>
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
            <input type="file" accept=".xml,.pdf" multiple className="hidden" onChange={(e) => onFiles(e.target.files)} />
            {t("uploadHint", lang)} · max 10 MB
          </label>
        </section>

        <section className="card p-5">
          <h3 className="mb-3 text-sm font-semibold">Processing results</h3>
          {results.length === 0 && <p className="text-xs text-[var(--ink-2)]">Process an invoice to see the three-way match here.</p>}
          <div className="space-y-3">
            {results.map((r, k) => (
              <div key={k} className="rounded-xl border border-[var(--hairline)] p-3 text-xs">
                <div className="flex items-center justify-between gap-2">
                  <span className="truncate font-mono">{r.invoice_number ?? r.file}</span>
                  <Status s={r.result} />
                </div>
                <div className="mt-1 text-[var(--ink-2)]">
                  {r.extraction === "llm" ? `PDF read by local LLM in ${r.llm_seconds}s, every figure checked against the document` : r.extraction === "deterministic" ? "UBL 2.1 parsed exactly (no AI needed)" : r.reason}
                </div>
                {r.exceptions?.map((e, j) => <div key={j} className="mt-1">• {e.message}</div>)}
                {r.result === "needs_review" && r.issues?.map((e, j) => <div key={j} className="mt-1 text-[var(--ink-2)]">• {e}</div>)}
              </div>
            ))}
          </div>
        </section>
      </div>

      <section className="card p-5">
        <div className="mb-3 flex items-center justify-between">
          <h3 className="text-sm font-semibold">{t("openExceptions", lang)}</h3>
          <span className="text-xs text-[var(--ink-2)]">{exc.length} open · {fmtUSD(exc.reduce((s, e) => s + (e.impact_usd ?? 0), 0))} at risk</span>
        </div>
        <div className="max-h-96 overflow-auto">
          <table className="data-table">
            <thead><tr><th>Invoice</th><th>Supplier</th><th>Issue</th><th>Expected</th><th>Invoiced</th><th>At risk</th><th></th></tr></thead>
            <tbody>
              {exc.map((e) => (
                <tr key={e.exception_id}>
                  <td className="font-mono text-[11px]">{e.invoice_number}</td>
                  <td className="max-w-[10rem] truncate" title={e.supplier_name}>{e.supplier_name}</td>
                  <td className="max-w-[22rem]">
                    <span className="flex items-start gap-1.5"><span className="dot mt-1" style={{ background: SEV[e.severity] }} aria-label={e.severity} />{e.message}</span>
                  </td>
                  <td>{e.expected ?? "—"}</td>
                  <td>{e.actual ?? "—"}</td>
                  <td className="whitespace-nowrap">{fmtMoney(e.amount_impact, e.currency)}</td>
                  <td className="whitespace-nowrap text-right">
                    <button className="chip mr-1" onClick={() => resolve(e.exception_id, "resolved")}>{t("resolve", lang)}</button>
                    <button className="chip" onClick={() => resolve(e.exception_id, "dismissed")}>{t("dismiss", lang)}</button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <section className="card p-5">
        <h3 className="mb-3 text-sm font-semibold">{t("recent", lang)}</h3>
        <div className="max-h-96 overflow-auto">
          <table className="data-table">
            <thead><tr><th>Invoice</th><th>Supplier</th><th>PO</th><th>Date</th><th>Total</th><th>Source</th><th>Status</th></tr></thead>
            <tbody>
              {invs.map((i) => (
                <tr key={i.invoice_id}>
                  <td className="font-mono text-[11px]">{i.invoice_number}</td>
                  <td className="max-w-[12rem] truncate">{i.supplier_name}</td>
                  <td className="font-mono text-[11px]">{i.po_number}</td>
                  <td>{i.issue_date?.slice(0, 10)}</td>
                  <td className="whitespace-nowrap">{fmtMoney(i.total, i.currency)}</td>
                  <td>{i.source_format.replace("ubl_", "UBL ").toUpperCase()} · {i.extraction}</td>
                  <td><Status s={i.status} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}

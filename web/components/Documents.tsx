"use client";
import { useEffect, useState } from "react";

import { API, get, post } from "@/lib/api";
import { Lang, t } from "@/lib/i18n";

type Doc = { doc_id: number; doc_type: string; title: string; language: string; supplier: string | null; chunks: number };
type Answer = { found: boolean; answer: string; verified: boolean; seconds?: number; sources: { n: number; title: string; section: string; page: number }[] };

export default function Documents({ lang }: { lang: Lang }) {
  const [docs, setDocs] = useState<Doc[]>([]);
  const [q, setQ] = useState("");
  const [busy, setBusy] = useState(false);
  const [a, setA] = useState<Answer | null>(null);

  useEffect(() => { get<Doc[]>("/api/documents").then(setDocs); }, []);

  const ask = async (question: string) => {
    if (!question.trim()) return;
    setQ(question);
    setBusy(true);
    setA(null);
    try {
      setA(await post<Answer>("/api/documents/ask", { question }));
    } finally {
      setBusy(false);
    }
  };

  const examples = lang === "es"
    ? ["¿Qué penalidad por retraso tiene el contrato con Textil Barcelona?", "¿Quién aprueba una orden de 20.000 dólares?", "¿El contrato con Brightway incluye descuento por volumen?"]
    : ["What is the claim period for defects with Little Makers Toys?", "What is the agreed price of SKU 85123A with Velas y Luz de Jalisco?", "Does the contract with Hogar Mediterráneo include a volume rebate?"];

  return (
    <div className="grid gap-6 lg:grid-cols-[1.3fr_1fr]">
      <section className="card p-5">
        <h3 className="mb-1 text-sm font-semibold">{t("askDocs", lang)}</h3>
        <p className="mb-4 text-xs text-[var(--ink-2)]">
          Hybrid retrieval (multilingual embeddings + keyword search) over 8 supplier contracts and the procurement policy. Every figure in the answer must appear in a cited clause, or the system says it does not know.
        </p>
        <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); ask(q); }}>
          <input value={q} onChange={(e) => setQ(e.target.value)} maxLength={1000}
            className="flex-1 rounded-xl border border-[var(--hairline)] bg-[var(--plane)] px-4 py-2.5 text-sm outline-none focus:border-[var(--axis)]" />
          <button className="btn btn-primary" disabled={busy}>{busy ? "…" : t("send", lang)}</button>
        </form>
        <div className="mt-3 flex flex-wrap gap-2">
          {examples.map((e) => <button key={e} className="chip text-left" onClick={() => ask(e)}>{e}</button>)}
        </div>
        {a && (
          <div className="mt-5 rounded-xl border border-[var(--hairline)] p-4">
            <p className="text-sm">{a.answer}</p>
            <div className="mt-3 flex flex-wrap items-center gap-2 text-[11px] text-[var(--ink-2)]">
              <span className="badge"><span className="dot" style={{ background: a.found ? "var(--good)" : "var(--warning)" }} />{a.found ? "Grounded in the documents" : t("notFound", lang)}</span>
              {a.seconds && <span>{a.seconds}s</span>}
            </div>
            {a.sources.length > 0 && (
              <ul className="mt-3 space-y-1 text-xs text-[var(--ink-2)]">
                {a.sources.map((s) => <li key={s.n}>[{s.n}] {s.title} — {s.section} (p. {s.page})</li>)}
              </ul>
            )}
          </div>
        )}
      </section>
      <section className="card p-5">
        <h3 className="mb-3 text-sm font-semibold">Indexed documents</h3>
        <table className="data-table">
          <thead><tr><th>Document</th><th>Lang</th><th>Chunks</th></tr></thead>
          <tbody>
            {docs.map((d) => (
              <tr key={d.doc_id}>
                <td><a className="hover:underline" href={`${API}/api/documents/${d.doc_id}/file`} target="_blank" rel="noreferrer">{d.title}</a></td>
                <td>{d.language.toUpperCase()}</td>
                <td>{d.chunks}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>
    </div>
  );
}

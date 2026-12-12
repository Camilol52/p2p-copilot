"use client";
import { useEffect, useState } from "react";

import { API, get, post, upload } from "@/lib/api";
import { Lang, t } from "@/lib/i18n";
import { play } from "@/lib/sound";
import { L, message } from "@/lib/translate";
import { useWorkspace } from "@/lib/workspace";

type Doc = { doc_id: number; doc_type: string; title: string; language: string; supplier: string | null; chunks: number; uploaded: boolean };
type Answer = { found: boolean; answer: string; verified: boolean; seconds?: number; sources: { n: number; title: string; section: string; page: number }[] };

export default function Documents({ lang }: { lang: Lang }) {
  const own = useWorkspace().active === "own";
  const [docs, setDocs] = useState<Doc[]>([]);
  const [only, setOnly] = useState<number | null>(null); // ask one document, or all of them
  const [adding, setAdding] = useState("");
  const [note, setNote] = useState<{ ok: boolean; text: string } | null>(null);
  const [drag, setDrag] = useState(false);
  const [q, setQ] = useState("");
  const [busy, setBusy] = useState(false);
  const [a, setA] = useState<Answer | null>(null);
  const [err, setErr] = useState("");

  useEffect(() => { get<Doc[]>("/api/documents").then(setDocs).catch(() => {}); }, []);

  const add = async (files: FileList | null) => {
    if (!files?.length || adding) return;
    setNote(null);
    for (const f of Array.from(files)) {
      setAdding(f.name);
      try {
        const r = await upload<{ doc_id: number; title: string; fragments?: number; already: boolean }>("/api/documents/upload", f);
        setDocs(await get<Doc[]>("/api/documents"));
        setOnly(r.doc_id);
        setA(null);
        setNote({ ok: true, text: r.already ? L(lang, `${r.title} was already here.`, `${r.title} ya estaba aquí.`)
          : L(lang, `Ready: ${r.title}. Ask something about it.`, `Listo: ${r.title}. Pregúntale algo.`) });
        play("success");
      } catch (e) {
        setNote({ ok: false, text: `${f.name}: ${message(String(e), lang)}` });
        play("error");
        break;
      }
    }
    setAdding("");
  };
  const remove = async (d: Doc) => {
    try {
      await post(`/api/documents/${d.doc_id}/delete`, {});
      setDocs((x) => x.filter((y) => y.doc_id !== d.doc_id));
      setOnly((o) => (o === d.doc_id ? null : o));
      setA(null);
      setNote({ ok: true, text: L(lang, `Removed: ${d.title}.`, `Se quitó: ${d.title}.`) });
      play("off");
    } catch (e) { setNote({ ok: false, text: message(String(e), lang) }); play("error"); }
  };

  const ask = async (question: string) => {
    if (question.trim().length < 2 || busy) return;
    setQ(question);
    setBusy(true);
    setA(null);
    setErr("");
    try {
      setA(await post<Answer>("/api/documents/ask", { question, doc_id: only }));
      play("receive");
    } catch (e) {
      setErr(message(String(e), lang));
      play("error");
    } finally {
      setBusy(false);
    }
  };

  const examples = only !== null || own ? (lang === "es"
    ? ["¿Cuánto se paga y cuándo?", "¿Qué penalidades o multas hay?", "¿Cómo se puede terminar el contrato?"]
    : ["How much is paid and when?", "What penalties are there?", "How can the contract be terminated?"]) : lang === "es"
    ? ["¿Qué penalidad por retraso tiene el contrato con Textil Barcelona?", "¿Quién aprueba una orden de 20.000 dólares?", "¿El contrato con Brightway incluye descuento por volumen?"]
    : ["What is the claim period for defects with Little Makers Toys?", "What is the agreed price of SKU 85123A with Velas y Luz de Jalisco?", "Does the contract with Hogar Mediterráneo include a volume rebate?"];

  return (
    <div className="grid gap-6 lg:grid-cols-[1.3fr_1fr]">
      <section className="card p-5">
        <h3 className="mb-1 text-sm font-semibold">{t("askDocs", lang)}</h3>
        <p className="mb-4 text-xs text-[var(--ink-2)]">
          {L(lang, "Ask in English or Spanish, whatever the language of the contract. Every figure in the answer must appear in a cited clause, or the system says it does not know.",
            "Pregunta en español o en inglés, sin importar el idioma del contrato. Cada cifra de la respuesta debe aparecer en una cláusula citada; si no, el sistema dice que no lo sabe.")}
        </p>
        <label className="mb-3 flex items-center gap-2 text-xs text-[var(--ink-2)]"><span className="shrink-0">{L(lang, "Search in", "Buscar en")}</span>
          <select className="field min-w-0 flex-1 !py-2 !text-[13px]" value={only ?? ""} onChange={(e) => { setOnly(e.target.value ? Number(e.target.value) : null); setA(null); }}>
            <option value="">{L(lang, `All the documents (${docs.length})`, `Todos los documentos (${docs.length})`)}</option>
            {docs.map((d) => <option key={d.doc_id} value={d.doc_id}>{d.title.replace(" — ", " · ")}</option>)}
          </select></label>
        <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); ask(q); }}>
          <input value={q} aria-label={t("askDocs", lang)} placeholder={L(lang, "Type a question…", "Escribe una pregunta…")} onChange={(e) => setQ(e.target.value)} maxLength={1000}
            className="field flex-1" />
          <button className="btn btn-primary" data-sound="send" disabled={busy || !docs.length || q.trim().length < 2}>{busy ? "…" : t("send", lang)}</button>
        </form>
        <div className="mt-3 flex flex-wrap gap-2">
          {examples.map((e) => <button key={e} className="chip text-left" data-sound="send" disabled={busy || !docs.length} onClick={() => ask(e)}>{e}</button>)}
        </div>
        {busy && <p role="status" className="mt-5 text-xs text-[var(--ink-2)]">{L(lang, "Reading the contracts…", "Leyendo los contratos…")}</p>}
        {err && <p role="alert" className="mt-5 text-sm">{err}</p>}
        {a && (
          <div className="mt-5 rounded-xl border border-[var(--hairline)] p-4">
            <p className="text-sm">{a.answer}</p>
            <div className="mt-3 flex flex-wrap items-center gap-2 text-[11px] text-[var(--ink-2)]">
              <span className="badge"><span className="dot" style={{ background: a.found ? "var(--good)" : "var(--warning)" }} />{a.found ? L(lang, "Grounded in the documents", "Respaldada por los documentos") : t("notFound", lang)}</span>
              {a.seconds && <span>{a.seconds}s</span>}
            </div>
            {a.sources.length > 0 && (
              <ul className="mt-3 space-y-1 text-xs text-[var(--ink-2)]">
                {a.sources.map((s) => <li key={s.n}>[{s.n}] {s.title.replace(" — ", " · ")}, {s.section} (p. {s.page})</li>)}
              </ul>
            )}
          </div>
        )}
      </section>
      <section className="card p-5">
        <h3 className="mb-1 text-sm font-semibold">{L(lang, "Documents", "Documentos")}</h3>
        <p className="mb-3 text-xs text-[var(--ink-2)]">{L(lang, "Add any contract in PDF: suppliers, rent, services. It is read on this computer.", "Agrega cualquier contrato en PDF: proveedores, arriendo, servicios. Se lee en este computador.")}</p>
        <label onDragOver={(e) => { e.preventDefault(); setDrag(true); }} onDragLeave={() => setDrag(false)}
          onDrop={(e) => { e.preventDefault(); setDrag(false); void add(e.dataTransfer.files); }}
          className={`mb-3 flex cursor-pointer flex-col items-center justify-center rounded-xl border border-dashed p-5 text-center text-xs text-[var(--ink-2)] transition ${drag ? "border-[var(--accent)]" : "border-[var(--axis)]"}`}>
          <input type="file" accept=".pdf" multiple className="sr-only" disabled={!!adding} onChange={(e) => { void add(e.target.files); e.target.value = ""; }} />
          <span className="text-sm font-semibold text-[var(--accent)]">{adding ? L(lang, "Reading…", "Leyendo…") : L(lang, "Upload a contract", "Subir un contrato")}</span>
          <span className="mt-0.5">{adding || L(lang, "Drop the PDF here or click to choose it · max 10 MB", "Arrastra el PDF aquí o haz clic para elegirlo · máx. 10 MB")}</span>
        </label>
        {note && <p role={note.ok ? "status" : "alert"} className="mb-3 flex items-center gap-2 text-xs"><span className="dot shrink-0" style={{ background: note.ok ? "var(--good)" : "var(--critical)" }} />{note.text}</p>}
        {docs.length > 0 && <table className="data-table">
          <thead><tr><th>{L(lang, "Document", "Documento")}</th><th>{L(lang, "Lang", "Idioma")}</th><th>{L(lang, "Clauses", "Cláusulas")}</th><th></th></tr></thead>
          <tbody>
            {docs.map((d) => (
              <tr key={d.doc_id}>
                <td><a className="hover:underline" href={`${API}/api/documents/${d.doc_id}/file`} target="_blank" rel="noreferrer">{d.title.replace(" — ", " · ")}</a></td>
                <td>{d.language.toUpperCase()}</td>
                <td>{d.chunks}</td>
                <td className="text-right">{d.uploaded && <button className="chip" aria-label={`${L(lang, "Remove", "Quitar")} ${d.title}`} onClick={() => remove(d)}>{L(lang, "Remove", "Quitar")}</button>}</td>
              </tr>
            ))}
          </tbody>
        </table>}
      </section>
    </div>
  );
}

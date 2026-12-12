"use client";
import { useEffect, useRef, useState } from "react";

import { post } from "@/lib/api";
import { Lang, t } from "@/lib/i18n";
import { play } from "@/lib/sound";
import { L, message } from "@/lib/translate";
import { useWorkspace } from "@/lib/workspace";

type Step = { step: number; tool: string; args: Record<string, unknown>; ok: boolean; seconds: number; result_preview?: string };
type Reply = { answer: string; verified: boolean; warning: string | null; trace: Step[]; seconds: number; model: string; error?: string };
type Msg = { role: "user" | "assistant"; content: string; reply?: Reply };

const SUGGESTIONS: Record<Lang, string[]> = {
  en: [
    "How much money is at risk in open invoice exceptions, and what drives it?",
    "Which supplier has the worst on-time delivery, and what does its contract say about late deliveries?",
    "Which products are at risk of stockout in Medellín?",
    "Who has to approve a purchase order of 20,000 USD?",
    "Prepare the draft purchase orders for Bogotá.",
  ],
  es: [
    "¿Cuánto dinero hay en riesgo por excepciones de facturas abiertas y qué lo explica?",
    "¿Qué proveedor tiene la peor puntualidad y qué dice su contrato sobre los retrasos?",
    "¿Qué productos están en riesgo de agotarse en Medellín?",
    "¿Cuál es el plazo de pago con Brightway y cuántas de sus facturas tienen excepciones?",
    "Prepara los borradores de órdenes de compra para Bogotá.",
  ],
};

const OWN: Record<Lang, string[]> = {
  en: ["How much did I sell and earn this year?", "What are my 5 best-selling products?", "Which category leaves the best margin?", "Which products may run out?", "Prepare the drafts of what I need to buy."],
  es: ["¿Cuánto vendí y cuánto gané este año?", "¿Cuáles son mis 5 productos más vendidos?", "¿Qué categoría deja mejor margen?", "¿Qué productos se pueden agotar?", "Prepara los borradores de lo que hay que comprar."],
};

const TOOL_LABEL: Record<string, string> = {
  verifier: "verifier",
};

function Markdownish({ text }: { text: string }) {
  // minimal, safe rendering: **bold** and line breaks (no HTML injection)
  return (
    <div className="space-y-1.5 text-sm leading-relaxed">
      {text.split("\n").map((line, i) => (
        <p key={i} className={line.trim().startsWith("*") || line.trim().startsWith("-") ? "pl-3" : ""}>
          {line.split(/(\*\*[^*]+\*\*)/g).map((part, j) =>
            part.startsWith("**") && part.endsWith("**") ? <strong key={j}>{part.slice(2, -2)}</strong> : <span key={j}>{part.replace(/^\s*[*-]\s+/, "• ")}</span>,
          )}
        </p>
      ))}
    </div>
  );
}

export default function Copilot({ lang }: { lang: Lang }) {
  const own = useWorkspace().active === "own";
  const [msgs, setMsgs] = useState<Msg[]>([]);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [elapsed, setElapsed] = useState(0);
  const end = useRef<HTMLDivElement>(null);

  useEffect(() => { end.current?.scrollIntoView({ behavior: "smooth", block: "nearest" }); }, [msgs, busy]);
  useEffect(() => {
    if (!busy) return;
    const start = Date.now();
    const id = setInterval(() => setElapsed(Math.round((Date.now() - start) / 1000)), 500);
    return () => clearInterval(id);
  }, [busy]);

  const send = async (q: string) => {
    if (q.trim().length < 2 || busy) return;
    const history = msgs.filter((m) => !m.reply || (m.reply.verified && m.reply.answer)).slice(-6).map((m) => ({ role: m.role, content: m.content }));
    setMsgs((m) => [...m, { role: "user", content: q }]);
    setInput("");
    setBusy(true);
    setElapsed(0);
    try {
      const r = await post<Reply>("/api/chat", { question: q, history });
      setMsgs((m) => [...m, { role: "assistant", content: r.answer || r.error || "", reply: r }]);
      play("receive");
    } catch (e) {
      setMsgs((m) => [...m, { role: "assistant", content: message(String(e), lang) }]);
      play("error");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="grid gap-6 lg:grid-cols-[1fr_18rem]">
      <section className="card flex min-h-[70vh] flex-col p-5">
        <div className="flex-1 space-y-5 overflow-auto">
          {msgs.length === 0 && (
            <div className="py-10 text-center">
              <span className="brand-mark mx-auto mb-4 block h-10 w-10 rounded-xl" aria-hidden />
              <p className="text-sm font-medium">{L(lang, "Ask in English or Spanish.", "Pregunta en español o en inglés.")}</p>
              <p className="mx-auto mt-1 max-w-md text-xs text-[var(--ink-2)]">
                {L(lang, "It answers with figures computed from the data, cites contract clauses and can draft purchase orders. It cannot approve, pay or change records.",
                  "Responde con cifras calculadas sobre los datos, cita cláusulas de los contratos y puede preparar borradores de órdenes. No puede aprobar, pagar ni cambiar registros.")}
              </p>
            </div>
          )}
          {msgs.map((m, i) =>
            m.role === "user" ? (
              <div key={i} className="ml-auto max-w-[80%] rounded-[20px] rounded-br-md bg-[var(--accent)] px-4 py-2.5 text-sm text-white shadow-sm">{m.content}</div>
            ) : (
              <div key={i} className="glass-strong max-w-[92%] rounded-[20px] rounded-bl-md px-4 py-3">
                <Markdownish text={m.content} />
                {m.reply && !m.reply.error && (
                  <div className="mt-2 flex flex-wrap items-center gap-2 text-[11px] text-[var(--ink-2)]">
                    <span className="badge">
                      <span className="dot" style={{ background: m.reply.verified ? "var(--good)" : "var(--warning)" }} />
                      {m.reply.verified ? t("verified", lang) : t("unverified", lang)}
                    </span>
                    <span>{Math.round(m.reply.seconds)} s · {m.reply.model}</span>
                  </div>
                )}
                {m.reply && m.reply.trace.length > 0 && (
                  <details className="mt-2 text-xs">
                    <summary className="cursor-pointer text-[var(--ink-2)]">{t("steps", lang)} ({m.reply.trace.length})</summary>
                    <ol className="mt-2 space-y-2 border-l border-[var(--hairline)] pl-3">
                      {m.reply.trace.map((s, j) => (
                        <li key={j}>
                          <span className="font-mono">{TOOL_LABEL[s.tool] ?? s.tool}</span>
                          <span className="text-[var(--ink-2)]"> {JSON.stringify(s.args)} · {s.seconds}s {s.ok ? "" : "· error"}</span>
                          {s.result_preview && <pre className="mt-1 max-h-24 overflow-auto whitespace-pre-wrap rounded bg-[var(--plane)] p-2 text-[10px] text-[var(--ink-2)]">{s.result_preview}</pre>}
                        </li>
                      ))}
                    </ol>
                  </details>
                )}
              </div>
            ),
          )}
          {busy && <div className="text-xs text-[var(--ink-2)]">{t("thinking", lang)} {elapsed}s</div>}
          <div ref={end} />
        </div>
        <form className="mt-4 flex gap-2" data-chat onSubmit={(e) => { e.preventDefault(); send(input); }}>
          <input value={input} onChange={(e) => setInput(e.target.value)} placeholder={t("ask", lang)} aria-label={t("ask", lang)} maxLength={2000}
            className="field flex-1" />
          <button className="btn btn-primary" data-sound="send" disabled={busy || input.trim().length < 2}>{t("send", lang)}</button>
        </form>
      </section>
      <aside className="space-y-2">
        <div className="flex items-center justify-between px-1 text-xs font-medium text-[var(--ink-2)]">
          <span>{L(lang, "Try", "Prueba con")}</span>
          {msgs.length > 0 && <button className="chip" disabled={busy} onClick={() => setMsgs([])}>{L(lang, "New chat", "Chat nuevo")}</button>}
        </div>
        {(own ? OWN : SUGGESTIONS)[lang].map((s) => (
          <button key={s} className="card w-full p-3.5 text-left text-xs transition-transform hover:-translate-y-0.5" data-sound="send" disabled={busy} onClick={() => send(s)}>{s}</button>
        ))}
      </aside>
    </div>
  );
}

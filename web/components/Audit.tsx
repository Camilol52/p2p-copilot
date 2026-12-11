"use client";
import { useEffect, useState } from "react";

import { get } from "@/lib/api";
import { Lang } from "@/lib/i18n";
import { actionName, entityName, L, roleName } from "@/lib/translate";

type Entry = { audit_id: number; ts: string; actor: string; action: string; entity: string; entity_id: string | null; details: string };

export default function Audit({ lang }: { lang: Lang }) {
  const [rows, setRows] = useState<Entry[]>([]);
  useEffect(() => { get<Entry[]>("/api/audit?limit=200").then(setRows); }, []);
  return (
    <section className="card p-5">
      <p className="mb-3 text-xs text-[var(--ink-2)]">{L(lang, "Every ingestion, match, AI question, draft and approval is recorded with its actor. The AI agent has no access to this table.", "Cada factura leída, cruce, pregunta a la IA, borrador y aprobación queda registrada con su responsable. El agente de IA no tiene acceso a esta tabla.")}</p>
      <div className="max-h-[75vh] overflow-auto">
        <table className="data-table">
          <thead><tr><th>{L(lang, "Time", "Hora")}</th><th>{L(lang, "Actor", "Responsable")}</th><th>{L(lang, "Action", "Acción")}</th><th>{L(lang, "Entity", "Elemento")}</th><th>{L(lang, "Details", "Detalles")}</th></tr></thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.audit_id}>
                <td className="whitespace-nowrap">{new Date(r.ts).toLocaleString(lang === "es" ? "es-CO" : "en-US", { dateStyle: "medium", timeStyle: "medium" })}</td>
                <td>{roleName(r.actor, lang)}</td>
                <td>{actionName(r.action, lang)}</td>
                <td>{entityName(r.entity, lang)}{r.entity_id ? ` · ${r.entity_id}` : ""}</td>
                <td className="max-w-[28rem] truncate font-mono text-[10px] text-[var(--ink-2)]" title={r.details}>{r.details}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

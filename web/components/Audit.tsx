"use client";
import { useEffect, useState } from "react";

import { get } from "@/lib/api";

type Entry = { audit_id: number; ts: string; actor: string; action: string; entity: string; entity_id: string | null; details: string };

export default function Audit() {
  const [rows, setRows] = useState<Entry[]>([]);
  useEffect(() => { get<Entry[]>("/api/audit?limit=200").then(setRows); }, []);
  return (
    <section className="card p-5">
      <p className="mb-3 text-xs text-[var(--ink-2)]">Every ingestion, match, AI question, draft and approval is recorded with its actor. The AI agent has no access to this table.</p>
      <div className="max-h-[75vh] overflow-auto">
        <table className="data-table">
          <thead><tr><th>Time</th><th>Actor</th><th>Action</th><th>Entity</th><th>Details</th></tr></thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.audit_id}>
                <td className="whitespace-nowrap">{r.ts.slice(0, 19).replace("T", " ")}</td>
                <td>{r.actor}</td>
                <td>{r.action}</td>
                <td className="font-mono text-[11px]">{r.entity}{r.entity_id ? ` · ${r.entity_id}` : ""}</td>
                <td className="max-w-[28rem] truncate font-mono text-[10px] text-[var(--ink-2)]" title={r.details}>{r.details}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

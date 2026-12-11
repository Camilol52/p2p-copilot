"use client";
import { useCallback, useEffect, useState } from "react";

import { fmtMoney, fmtNum, get, post } from "@/lib/api";
import { Lang, t } from "@/lib/i18n";

type PO = {
  po_number: string; supplier: string; supplier_name: string; site: string; order_date: string; currency: string; status: string;
  created_by: string; approved_by: string | null; amount: number; amount_usd: number; lines: number;
};

export default function Approvals({ lang, user }: { lang: Lang; user: string }) {
  const [pos, setPos] = useState<PO[]>([]);
  const [roles, setRoles] = useState<Record<string, string>>({});
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [status, setStatus] = useState("draft");

  const load = useCallback(async () => {
    const list = await get<PO[]>(`/api/purchase-orders?status=${status}`);
    setPos(list);
    const r: Record<string, string> = {};
    await Promise.all(list.map(async (p) => {
      r[p.po_number] = (await get<{ required_role: string }>(`/api/approval-rule?amount_usd=${p.amount_usd}&site=${p.site}`)).required_role;
    }));
    setRoles(r);
  }, [status]);
  // eslint-disable-next-line react-hooks/set-state-in-effect -- initial data load
  useEffect(() => { load(); }, [load]);

  const decide = async (po: string, approve: boolean) => {
    try {
      const r = await post<{ status: string }>(`/api/purchase-orders/${po}/decision`, { approve, note: "" });
      setMsg({ ok: true, text: `${po}: ${r.status} by ${user}` });
    } catch (e) {
      setMsg({ ok: false, text: e instanceof Error ? e.message : String(e) });
    }
    load();
  };

  return (
    <div className="space-y-4">
      <div className="card p-4 text-xs text-[var(--ink-2)]">
        Policy: up to USD 1,500 → site manager of that site · up to USD 12,000 → head of procurement · above → CFO.
        The person (or AI agent) who created a draft can never approve it. AI agents cannot approve at all. Every decision is written to the audit log.
      </div>
      <div className="flex items-center gap-2">
        <div className="seg">
          {["draft", "approved", "rejected", "received"].map((s) => (
            <button key={s} aria-pressed={status === s} onClick={() => setStatus(s)} className="capitalize">{s}</button>
          ))}
        </div>
        <span className="ml-auto text-xs text-[var(--ink-2)]">acting as <b>{user}</b></span>
      </div>
      {msg && (
        <div className="card flex items-center gap-2 p-3 text-sm">
          <span className="dot" style={{ background: msg.ok ? "var(--good)" : "var(--critical)" }} />{msg.text}
        </div>
      )}
      <section className="card p-5">
        <table className="data-table">
          <thead><tr><th>PO</th><th>Supplier</th><th>Site</th><th>Lines</th><th>Amount</th><th>USD</th><th>Created by</th><th>{t("requires", lang)}</th><th></th></tr></thead>
          <tbody>
            {pos.length === 0 && <tr><td colSpan={9} className="text-[var(--ink-2)]">Nothing here. Create drafts in Planning or ask the copilot.</td></tr>}
            {pos.map((p) => (
              <tr key={p.po_number}>
                <td className="font-mono text-[11px]">{p.po_number}</td>
                <td className="max-w-[12rem] truncate">{p.supplier_name}</td>
                <td>{p.site}</td>
                <td>{p.lines}</td>
                <td className="whitespace-nowrap">{fmtMoney(p.amount, p.currency)}</td>
                <td>{fmtNum(p.amount_usd, 2)}</td>
                <td>{p.created_by}</td>
                <td>{p.status === "draft" ? roles[p.po_number] ?? "…" : p.approved_by ?? "—"}</td>
                <td className="whitespace-nowrap text-right">
                  {p.status === "draft" && (
                    <>
                      <button className="btn btn-primary mr-1" onClick={() => decide(p.po_number, true)}>{t("approve", lang)}</button>
                      <button className="btn" onClick={() => decide(p.po_number, false)}>{t("reject", lang)}</button>
                    </>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>
    </div>
  );
}

"use client";
import { useCallback, useEffect, useState } from "react";

import { fmtMoney, fmtNum, get, post } from "@/lib/api";
import { Lang, t } from "@/lib/i18n";
import { play } from "@/lib/sound";
import { L, message, roleName, statusName } from "@/lib/translate";
import { useWorkspace } from "@/lib/workspace";

type PO = {
  po_number: string; supplier: string; supplier_name: string; site: string; order_date: string; currency: string; status: string;
  created_by: string; approved_by: string | null; amount: number; amount_usd: number; lines: number;
};

export default function Approvals({ lang, user }: { lang: Lang; user: string }) {
  const { currency } = useWorkspace();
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
      setMsg({ ok: true, text: `${po}: ${statusName(r.status, lang)} · ${roleName(user, lang)}` });
      play(approve ? "success" : "off");
    } catch (e) {
      setMsg({ ok: false, text: message(String(e), lang) });
      play("error");
    }
    load();
  };

  return (
    <div className="space-y-4">
      <div className="card p-4 text-xs text-[var(--ink-2)]">
        {L(lang, "Policy: up to USD 1,500, the manager of that site approves; up to USD 12,000, the head of procurement; above that, the CFO. Whoever created a draft can never approve it, and AI agents cannot approve at all. Every decision is written to the audit log.",
          "Política: hasta USD 1.500 aprueba la gerencia de esa sede; hasta USD 12.000, el jefe de compras; por encima, la dirección financiera. Quien crea un borrador no puede aprobarlo y un agente de IA nunca puede aprobar. Cada decisión queda en la auditoría.")}
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <div className="seg">
          {["draft", "approved", "rejected", "received"].map((s) => (
            <button key={s} aria-pressed={status === s} onClick={() => setStatus(s)} >{statusName(s, lang)}</button>
          ))}
        </div>
        <span className="ml-auto text-xs text-[var(--ink-2)]">{t("actingAs", lang)} <b>{roleName(user, lang)}</b></span>
      </div>
      {msg && (
        <div className="card flex items-center gap-2 p-3 text-sm">
          <span className="dot" style={{ background: msg.ok ? "var(--good)" : "var(--critical)" }} />{msg.text}
        </div>
      )}
      <section className="card overflow-x-auto p-5">
        <table className="data-table">
          <thead><tr><th>{L(lang, "PO", "Orden")}</th><th>{L(lang, "Supplier", "Proveedor")}</th><th>{t("site", lang)}</th><th>{L(lang, "Lines", "Líneas")}</th><th>{L(lang, "Amount", "Valor")}</th><th>{L(lang, `In ${currency}`, `En ${currency}`)}</th><th>{L(lang, "Created by", "Creada por")}</th><th>{status === "draft" ? t("requires", lang) : L(lang, "Approved by", "Aprobada por")}</th><th></th></tr></thead>
          <tbody>
            {pos.length === 0 && <tr><td colSpan={9} className="text-[var(--ink-2)]">{L(lang, "Nothing here. Create drafts in Planning or ask the copilot.", "No hay nada aquí. Crea borradores en Planeación o pídeselos al copiloto.")}</td></tr>}
            {pos.map((p) => (
              <tr key={p.po_number}>
                <td className="font-mono text-[11px]">{p.po_number}</td>
                <td className="max-w-[12rem] truncate">{p.supplier_name}</td>
                <td>{p.site}</td>
                <td>{p.lines}</td>
                <td className="whitespace-nowrap">{fmtMoney(p.amount, p.currency)}</td>
                <td>{fmtNum(p.amount_usd, 2)}</td>
                <td>{roleName(p.created_by, lang)}</td>
                <td>{p.status === "draft" ? (roles[p.po_number] ? roleName(roles[p.po_number], lang) : "…") : p.approved_by ? roleName(p.approved_by, lang) : "—"}</td>
                <td className="whitespace-nowrap text-right">
                  {p.status === "draft" && (
                    <>
                      <button className="btn btn-primary mr-1" data-sound="none" onClick={() => decide(p.po_number, true)}>{t("approve", lang)}</button>
                      <button className="btn" data-sound="none" onClick={() => decide(p.po_number, false)}>{t("reject", lang)}</button>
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

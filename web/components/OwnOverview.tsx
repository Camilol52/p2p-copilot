"use client";
// Summary of a company loaded from Excel. It shows the year so far with the same report the person can download.
import { useEffect, useState } from "react";

import { post } from "@/lib/api";
import { Key, Lang } from "@/lib/i18n";
import { L, message } from "@/lib/translate";
import { useWorkspace } from "@/lib/workspace";
import { Report, ReportView } from "./Reports";

export default function OwnOverview({ lang, onOpen }: { lang: Lang; onOpen: (k: Key) => void }) {
  const { today, first } = useWorkspace();
  const [r, setR] = useState<Report | null>(null);
  const [err, setErr] = useState("");
  const start = [`${today.slice(0, 4)}-01-01`, first ?? ""].sort().at(-1)!;
  useEffect(() => {
    let alive = true;
    post<Report>("/api/reports", { kind: "executive", start, end: today, lang })
      .then((x) => { if (alive) setR(x); })
      .catch((e) => { if (alive) setErr(message(String(e), lang)); });
    return () => { alive = false; };
  }, [start, today, lang]);
  return (
    <div className="space-y-5">
      <div className="flex flex-wrap gap-2">
        <button className="btn" onClick={() => onOpen("planning")}>{L(lang, "What to buy", "Qué comprar")}</button>
        <button className="btn" onClick={() => onOpen("invoices")}>{L(lang, "Check an invoice", "Revisar una factura")}</button>
        <button className="btn" onClick={() => onOpen("data")}>{L(lang, "Change the data", "Cambiar los datos")}</button>
      </div>
      {err && <p role="alert" className="text-sm">{err}</p>}
      {r ? <ReportView r={r} lang={lang} id="overview" /> : !err && <p className="px-2 text-sm text-[var(--ink-2)]">{L(lang, "Preparing the summary…", "Preparando el resumen…")}</p>}
    </div>
  );
}

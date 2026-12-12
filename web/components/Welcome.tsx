"use client";
import { Key, Lang } from "@/lib/i18n";
import { setSettings } from "@/lib/settings";
import { L } from "@/lib/translate";

/** The first thing a new person reads: what this is, and three things to do with it. */
export default function Welcome({ lang, onOpen }: { lang: Lang; onOpen: (k: Key) => void }) {
  const doors: { k: Key; a: string; b: string }[] = [
    { k: "copilot", a: L(lang, "Ask a question", "Haz una pregunta"), b: L(lang, "“Which products may run out?” It answers with your figures and shows where they came from.", "«¿Qué productos se pueden agotar?» Responde con las cifras y muestra de dónde salieron.") },
    { k: "reports", a: L(lang, "Make a report", "Saca un reporte"), b: L(lang, "Profit, purchases or stock, in PDF or Excel, ready for your manager.", "Ganancias, compras o inventario, en PDF o Excel, listo para tu jefe.") },
    { k: "data", a: L(lang, "Use your own data", "Usa tus propios datos"), b: L(lang, "Upload your sales in Excel and every screen changes to your company.", "Sube tus ventas en Excel y todas las pantallas pasan a tu empresa.") },
  ];
  return (
    <section className="card rise p-6">
      <div className="flex items-start justify-between gap-4">
        <div className="max-w-[70ch]">
          <h2 className="text-xl font-bold tracking-tight">{L(lang, "An AI assistant for a company's purchases", "Un asistente de IA para las compras de una empresa")}</h2>
          <p className="mt-1.5 text-sm leading-relaxed text-[var(--ink-2)]">
            {L(lang, "It checks supplier invoices before they are paid, tells you what to buy, reads your contracts and prepares reports. It runs on this computer, so your data never leaves it. You are looking at an invented company.",
              "Revisa las facturas de proveedores antes de pagarlas, te dice qué comprar, lee tus contratos y prepara reportes. Funciona en este computador, así que tus datos no salen de aquí. Lo que ves es una empresa inventada.")}
          </p>
        </div>
        <button className="btn shrink-0" onClick={() => setSettings({ welcomed: true })}>{L(lang, "Got it", "Entendido")}</button>
      </div>
      <div className="mt-5 grid gap-3 md:grid-cols-3">
        {doors.map((d) => (
          <button key={d.k} onClick={() => onOpen(d.k)} className="rounded-[18px] bg-[var(--surface-strong)] p-4 text-left transition-transform hover:-translate-y-0.5">
            <span className="text-sm font-semibold text-[var(--accent)]">{d.a}</span>
            <span className="mt-1 block text-xs leading-relaxed text-[var(--ink-2)]">{d.b}</span>
          </button>
        ))}
      </div>
    </section>
  );
}

"use client";
import { useCallback, useEffect, useState } from "react";

import { Area, ChartCard, HBar, Ring, useCountUp } from "@/components/charts";
import { fmtCOP, fmtNum, fmtPct, get, post } from "@/lib/api";
import { Lang } from "@/lib/i18n";
import { play } from "@/lib/sound";
import { category, L, message, modality, reviewReason } from "@/lib/translate";

type Summary = {
  contracts: number; entities: number; suppliers: number; value_cop: number; median_cop: number; direct_share: number;
  sme_share: number; implausible: number; over_billed: number; latest_signed: string; loaded_at: string;
  top10_supplier_share: number; hhi: number; source: string;
};
type Month = { month: string; contracts: number; value_cop: number; direct_share: number };
type Agg = { contracts: number; value_cop: number } & Record<string, string | number>;
type Sup = { supplier: string; supplier_nit: string; contracts: number; entities: number; value_cop: number; is_sme: boolean };
type Rev = { contract_id: string; entity: string; supplier: string; category: string; modality: string; signed_at: string; value_cop: number; billed_cop: number; robust_z: number; reason: string };
type Latest = { contract_id: string; signed_at: string; entity: string; supplier: string; category: string; modality: string; value_cop: number };

const REASON_TONE: Record<string, string> = {
  "value looks like a data-entry error": "var(--critical)",
  "billed above contract value": "var(--serious)",
  "value far above category norm": "var(--warning)",
};

function Tile({ label, value, format, sub }: { label: string; value?: number; format: (v: number) => string; sub?: string }) {
  const v = useCountUp(value);
  return (
    <div className="card rise p-5">
      <div className="text-xs font-medium text-[var(--ink-2)]">{label}</div>
      <div className="mt-1.5 text-[26px] font-semibold leading-none tracking-tight tabular-nums">{value == null ? "—" : format(v)}</div>
      {sub && <div className="mt-2 text-xs text-[var(--ink-2)]">{sub}</div>}
    </div>
  );
}

const titleCase = (s: string) => s.toLowerCase().replace(/(^|\s|\.)\S/g, (m) => m.toUpperCase());

export default function PublicMarket({ lang }: { lang: Lang }) {
  const [s, setS] = useState<Summary | null>(null);
  const [months, setMonths] = useState<Month[]>([]);
  const [cats, setCats] = useState<Agg[]>([]);
  const [deps, setDeps] = useState<Agg[]>([]);
  const [mods, setMods] = useState<Agg[]>([]);
  const [sups, setSups] = useState<Sup[]>([]);
  const [rev, setRev] = useState<Rev[]>([]);
  const [latest, setLatest] = useState<Latest[]>([]);
  const [syncing, setSyncing] = useState(false);
  const [syncMsg, setSyncMsg] = useState<string | null>(null);
  const [metric, setMetric] = useState<"value" | "count">("value");
  const es = lang === "es";

  const load = useCallback(() => {
    get<Summary>("/api/public/summary").then(setS);
    get<Month[]>("/api/public/monthly").then(setMonths);
    get<Agg[]>("/api/public/categories?n=10").then(setCats);
    get<Agg[]>("/api/public/departments?n=10").then(setDeps);
    get<Agg[]>("/api/public/modalities").then(setMods);
    get<Sup[]>("/api/public/suppliers?n=10").then(setSups);
    get<Rev[]>("/api/public/review?n=20").then(setRev);
    get<Latest[]>("/api/public/latest?n=10").then(setLatest);
  }, []);
   
  useEffect(() => { load(); }, [load]);

  const sync = async () => {
    setSyncing(true);
    setSyncMsg(null);
    try {
      const r = await post<{ new_rows: number }>("/api/public/sync", {});
      setSyncMsg(r.new_rows ? L(lang, `${r.new_rows} new contracts from datos.gov.co`, `${r.new_rows} contratos nuevos de datos.gov.co`) : es ? "Ya está al día" : "Already up to date");
      play(r.new_rows ? "rise" : "notify");
      load();
    } catch (e) {
      setSyncMsg(message(String(e), lang));
      play("error");
    } finally {
      setSyncing(false);
    }
  };

  if (s && !s.contracts) {
    return (
      <div className="card p-8 text-sm">
        {L(lang, "No public data loaded yet.", "Aún no hay datos públicos cargados.")}
        <button className="btn btn-primary ml-3" data-sound="send" onClick={sync} disabled={syncing}>{syncing ? L(lang, "Downloading…", "Descargando…") : L(lang, "Download now", "Descargar ahora")}</button>
      </div>
    );
  }

  const direct = months.map((m) => ({ label: m.month, value: m.direct_share * 100, note: `${fmtNum(m.contracts)} ${L(lang, "contracts", "contratos")}` }));
  const monthly = months.map((m) => ({ label: m.month, value: metric === "value" ? m.value_cop : m.contracts,
    note: metric === "value" ? `${fmtNum(m.contracts)} ${L(lang, "contracts", "contratos")}` : fmtCOP(m.value_cop) }));
  const peak = [...months].sort((a, b) => (metric === "value" ? b.value_cop - a.value_cop : b.contracts - a.contracts))[0];

  return (
    <div className="space-y-6">
      <section className="card rise overflow-hidden p-6">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="max-w-2xl">
            <div className="eyebrow mb-1">{es ? "Datos reales · Colombia" : "Real data · Colombia"}</div>
            <h2 className="text-xl font-semibold tracking-tight">
              {es ? "Compras públicas de bienes en SECOP II" : "Public purchases of goods in SECOP II"}
            </h2>
            <p className="mt-1.5 text-sm leading-relaxed text-[var(--ink-2)]">
              {es
                ? "Cada contrato de compraventa o suministro firmado por una entidad pública con una empresa desde enero de 2025. Fuente abierta de datos.gov.co; sin datos de personas naturales."
                : "Every goods purchase or supply contract signed by a Colombian public entity with a company since January 2025. Open data from datos.gov.co; no data about private individuals."}
            </p>
          </div>
          <div className="flex flex-col items-end gap-2">
            <button className="btn btn-primary" data-sound="send" onClick={sync} disabled={syncing}>
              {syncing ? (es ? "Sincronizando…" : "Syncing…") : es ? "Traer contratos nuevos" : "Fetch new contracts"}
            </button>
            <span className="text-[11px] text-[var(--ink-3)]">
              {es ? "Último firmado" : "Latest signed"} {s?.latest_signed?.slice(0, 10) ?? "…"} ·{" "}
              <a className="underline decoration-dotted" href={s?.source} target="_blank" rel="noreferrer">datos.gov.co</a>
            </span>
            {syncMsg && <span className="badge"><span className="dot live-dot" style={{ background: "var(--good)" }} />{syncMsg}</span>}
          </div>
        </div>
      </section>

      <div className="grid grid-cols-2 gap-4 xl:grid-cols-5">
        <Tile label={es ? "Contratos" : "Contracts"} value={s?.contracts} format={(v) => fmtNum(Math.round(v))} />
        <Tile label={es ? "Valor contratado" : "Contracted value"} value={s?.value_cop} format={fmtCOP}
          sub={s ? `${s.implausible} ${es ? "valores imposibles excluidos" : "impossible values excluded"}` : ""} />
        <Tile label={es ? "Contrato típico (mediana)" : "Typical contract (median)"} value={s?.median_cop} format={fmtCOP} />
        <Tile label={es ? "Entidades compradoras" : "Buying entities"} value={s?.entities} format={(v) => fmtNum(Math.round(v))} />
        <Tile label={es ? "Empresas proveedoras" : "Supplier companies"} value={s?.suppliers} format={(v) => fmtNum(Math.round(v))} />
      </div>

      <div className="grid gap-6 xl:grid-cols-[1.6fr_1fr]">
        <ChartCard
          title={metric === "value" ? (es ? "Valor firmado por mes (COP)" : "Value signed per month (COP)") : (es ? "Contratos firmados por mes" : "Contracts signed per month")}
          subtitle={peak ? (es ? `Pico en ${peak.month}` : `Peak in ${peak.month}`) + (peak.month.endsWith("-12")
            ? (es ? ": cierre del año presupuestal" : ": year-end budget execution") : "") + (es ? " · diciembre de 2026 va a la fecha" : " · December 2026 is month to date") : undefined}
          action={
            <div className="seg">
              <button aria-pressed={metric === "value"} onClick={() => setMetric("value")}>{es ? "Valor" : "Value"}</button>
              <button aria-pressed={metric === "count"} onClick={() => setMetric("count")}>{es ? "Cantidad" : "Count"}</button>
            </div>
          }
          table={{ columns: [L(lang, "Month", "Mes"), L(lang, "Contracts", "Contratos"), L(lang, "Value (COP)", "Valor (COP)")], rows: months.map((m) => [m.month, fmtNum(m.contracts), fmtCOP(m.value_cop)]) }}>
          <Area key={metric} data={monthly} format={(v) => (metric === "value" ? fmtCOP(v).replace("COP ", "") : fmtNum(v))} />
        </ChartCard>
        <section className="card rise p-6">
          <h3 className="text-[15px] font-semibold tracking-tight">{es ? "¿Qué tan abierta es la competencia?" : "How open is the competition?"}</h3>
          <p className="mb-5 mt-0.5 text-xs text-[var(--ink-2)]">{es ? "Sobre todos los contratos del período" : "Across every contract in the period"}</p>
          <div className="space-y-5">
            <Ring value={1 - (s?.direct_share ?? 0)} label={es ? "Con proceso competitivo" : "Competitive process"}
              sub={es ? "todo lo que no es contratación directa" : "everything except direct awards"} />
            <Ring value={s?.sme_share ?? 0} label={es ? "Adjudicados a pymes" : "Awarded to SMEs"}
              sub={es ? "proveedor marcado como pyme" : "supplier flagged as a small or medium business"} />
            <Ring value={s?.top10_supplier_share ?? 0} label={es ? "En manos de 10 proveedores" : "Held by the top 10 suppliers"}
              sub={s ? `HHI ${fmtNum(s.hhi, 0)}: ${es ? "mercado poco concentrado" : "unconcentrated market"}` : ""} />
          </div>
        </section>
      </div>

      <ChartCard title={es ? "Contratación directa por mes (% de contratos)" : "Direct awards per month (% of contracts)"}
        subtitle={es
          ? "La Ley de Garantías prohíbe la contratación directa en los 4 meses previos a la elección presidencial: se ve la carrera de enero y el desplome de febrero a junio de 2026."
          : "Colombia's Ley de Garantías bans direct awards in the 4 months before a presidential election: the January rush and the February–June collapse in 2026 are visible."}
        table={{ columns: [L(lang, "Month", "Mes"), L(lang, "Direct awards", "Contratación directa")], rows: direct.map((d) => [d.label, fmtPct(d.value / 100)]) }}>
        <Area data={direct} format={(v) => fmtPct(v / 100, 0)} height={200}
          band={{ from: "2026-02", to: "2026-06", label: es ? "Ley de Garantías" : "Election-law restriction" }} />
      </ChartCard>

      <div className="grid gap-6 xl:grid-cols-2">
        <ChartCard title={es ? "Qué se compra (valor, COP)" : "What is bought (value, COP)"} subtitle={es ? "Segmento UNSPSC de la categoría principal" : "UNSPSC segment of the main category"}
          table={{ columns: [L(lang, "Category", "Categoría"), L(lang, "Contracts", "Contratos"), L(lang, "Value", "Valor")], rows: cats.map((c) => [category(String(c.category), lang), fmtNum(c.contracts), fmtCOP(c.value_cop)]) }}>
          <HBar data={cats.map((c) => ({ label: category(String(c.category), lang), value: c.value_cop, note: `${fmtNum(c.contracts)} ${L(lang, "contracts", "contratos")}` }))} format={fmtCOP} />
        </ChartCard>
        <ChartCard title={es ? "Dónde se compra (valor, COP)" : "Where it is bought (value, COP)"}
          table={{ columns: [L(lang, "Department", "Departamento"), L(lang, "Contracts", "Contratos"), L(lang, "Value", "Valor")], rows: deps.map((c) => [String(c.department), fmtNum(c.contracts), fmtCOP(c.value_cop)]) }}>
          <HBar data={deps.map((c) => ({ label: String(c.department), value: c.value_cop, note: `${fmtNum(c.contracts)} ${L(lang, "contracts", "contratos")}` }))} format={fmtCOP} />
        </ChartCard>
      </div>

      <div className="grid gap-6 xl:grid-cols-[1fr_1.2fr]">
        <ChartCard title={es ? "Cómo se compra (n.º de contratos)" : "How it is bought (number of contracts)"}
          table={{ columns: [L(lang, "Method", "Modalidad"), L(lang, "Contracts", "Contratos"), L(lang, "Value", "Valor")], rows: mods.map((c) => [modality(String(c.modality), lang), fmtNum(c.contracts), fmtCOP(c.value_cop)]) }}>
          <HBar labelWidth="13rem" data={mods.slice(0, 8).map((c) => ({ label: modality(String(c.modality), lang), value: c.contracts, note: fmtCOP(c.value_cop) }))} format={(v) => fmtNum(v)} />
        </ChartCard>
        <section className="card rise p-6">
          <h3 className="mb-3 text-[15px] font-semibold tracking-tight">{es ? "Mayores proveedores" : "Largest suppliers"}</h3>
          <div className="max-h-[20rem] overflow-auto rounded-xl">
            <table className="data-table">
              <thead><tr><th>{es ? "Empresa" : "Company"}</th><th>{es ? "Contratos" : "Contracts"}</th><th>{es ? "Entidades" : "Entities"}</th><th>{es ? "Valor" : "Value"}</th></tr></thead>
              <tbody>
                {sups.map((p) => (
                  <tr key={p.supplier_nit + p.supplier}>
                    <td className="max-w-[16rem] truncate" title={p.supplier}>{titleCase(p.supplier)}{p.is_sme && <span className="badge ml-2">{L(lang, "SME", "Pyme")}</span>}</td>
                    <td>{fmtNum(p.contracts)}</td><td>{fmtNum(p.entities)}</td><td className="whitespace-nowrap">{fmtCOP(p.value_cop)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      </div>

      <section className="card rise p-6">
        <div className="mb-3 flex flex-wrap items-end justify-between gap-2">
          <div>
            <h3 className="text-[15px] font-semibold tracking-tight">{es ? "Cola de revisión" : "Review queue"}</h3>
            <p className="mt-0.5 text-xs text-[var(--ink-2)]">
              {es
                ? "Las mismas reglas que la app aplica a sus facturas: valores imposibles, facturado por encima del contrato y valores muy por encima de lo normal en su categoría (z robusto ≥ 4)."
                : "The same checks the app runs on its own invoices: impossible values, billed above contract value, and values far above their category norm (robust z ≥ 4)."}
            </p>
          </div>
          <span className="text-xs text-[var(--ink-2)]">{s ? `${s.over_billed} ${es ? "facturados de más" : "over-billed"} · ${s.implausible} ${es ? "imposibles" : "impossible"}` : ""}</span>
        </div>
        <div className="max-h-[26rem] overflow-auto rounded-xl">
          <table className="data-table">
            <thead><tr><th>{es ? "Motivo" : "Why"}</th><th>{es ? "Entidad" : "Entity"}</th><th>{es ? "Proveedor" : "Supplier"}</th><th>{es ? "Categoría" : "Category"}</th><th>{es ? "Valor" : "Value"}</th><th>{es ? "Facturado" : "Billed"}</th><th>z</th></tr></thead>
            <tbody>
              {rev.map((r) => (
                <tr key={r.contract_id}>
                  <td><span className="badge"><span className="dot" style={{ background: REASON_TONE[r.reason] }} />{reviewReason(r.reason, lang)}</span></td>
                  <td className="max-w-[14rem] truncate" title={r.entity}>{titleCase(r.entity)}</td>
                  <td className="max-w-[12rem] truncate" title={r.supplier}>{titleCase(r.supplier)}</td>
                  <td>{category(r.category, lang)}</td>
                  <td className="whitespace-nowrap">{fmtCOP(r.value_cop)}</td>
                  <td className="whitespace-nowrap">{fmtCOP(r.billed_cop)}</td>
                  <td>{fmtNum(r.robust_z, 1)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <section className="card rise p-6">
        <h3 className="mb-3 text-[15px] font-semibold tracking-tight">{es ? "Firmados más recientemente" : "Most recently signed"}</h3>
        <div className="grid gap-2 md:grid-cols-2">
          {latest.map((l) => (
            <div key={l.contract_id} className="rounded-2xl bg-[var(--surface)] p-3">
              <div className="flex items-baseline justify-between gap-2">
                <span className="truncate text-[13px] font-medium" title={l.entity}>{titleCase(l.entity)}</span>
                <span className="whitespace-nowrap text-[13px] font-semibold tabular-nums">{fmtCOP(l.value_cop)}</span>
              </div>
              <div className="mt-0.5 truncate text-[11px] text-[var(--ink-2)]">
                {l.signed_at?.slice(0, 10)} · {category(l.category, lang)} · {titleCase(l.supplier)}
              </div>
            </div>
          ))}
        </div>
      </section>
    </div>
  );
}

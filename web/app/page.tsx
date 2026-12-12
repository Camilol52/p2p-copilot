"use client";
import { useEffect, useState } from "react";

import { get } from "@/lib/api";
import { Key, Lang, t } from "@/lib/i18n";
import { applyTheme, setSettings, switchTheme, useDark, useInBrowser, useSettings } from "@/lib/settings";
import { listenToTaps, play } from "@/lib/sound";
import { L, roleName } from "@/lib/translate";
import { setWorkspace, useWorkspace, Workspace } from "@/lib/workspace";
import Overview from "@/components/Overview";
import OwnOverview from "@/components/OwnOverview";
import MyData from "@/components/MyData";
import Welcome from "@/components/Welcome";
import Invoices from "@/components/Invoices";
import Planning from "@/components/Planning";
import Approvals from "@/components/Approvals";
import Copilot from "@/components/Copilot";
import Documents from "@/components/Documents";
import Audit from "@/components/Audit";
import PublicMarket from "@/components/PublicMarket";
import Reports from "@/components/Reports";
import SettingsPanel, { Avatar } from "@/components/Settings";

const TABS: Key[] = ["overview", "copilot", "reports", "invoices", "planning", "approvals", "documents", "data", "public", "audit"];
const WITH_CHARTS: Key[] = ["overview", "planning", "public"];

const ICONS: Record<string, string> = {
  overview: "M4 13h6V4H4v9Zm0 7h6v-5H4v5Zm10 0h6v-9h-6v9Zm0-16v5h6V4h-6Z",
  copilot: "M12 3l1.9 4.6L18.5 9.5l-4.6 1.9L12 16l-1.9-4.6L5.5 9.5l4.6-1.9L12 3Zm6 11 .9 2.1 2.1.9-2.1.9L18 20l-.9-2.1L15 17l2.1-.9L18 14Z",
  reports: "M12 4v11m0 0 4-4m-4 4-4-4M5 19h14",
  invoices: "M7 3h7l5 5v13H7V3Zm7 0v5h5M10 12h6M10 16h6",
  planning: "M4 19h16M6 16l4-5 3 3 5-7",
  approvals: "M5 12l4 4 10-10",
  documents: "M6 3h9l3 3v15H6V3Zm3 6h6M9 13h6M9 17h4",
  public: "M3 10l9-6 9 6M5 10v9h14v-9M9 19v-5h6v5",
  data: "M4 6c0-1.7 3.6-3 8-3s8 1.3 8 3-3.6 3-8 3-8-1.3-8-3Zm0 0v12c0 1.7 3.6 3 8 3s8-1.3 8-3V6M4 12c0 1.7 3.6 3 8 3s8-1.3 8-3",
  audit: "M12 7v5l3 2M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18Z",
  sun: "M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8ZM12 2.5v2M12 19.5v2M4.2 4.2l1.5 1.5M18.3 18.3l1.5 1.5M2.5 12h2M19.5 12h2M4.2 19.8l1.5-1.5M18.3 5.7l1.5-1.5",
  moon: "M20 14.5A8.5 8.5 0 0 1 9.5 4 8.5 8.5 0 1 0 20 14.5Z",
};

function Icon({ k }: { k: string }) {
  return (
    <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7"
      strokeLinecap="round" strokeLinejoin="round" aria-hidden><path d={ICONS[k]} /></svg>
  );
}

type Health = { ollama: boolean; llm_model: string; invoices: number };

/** Language, theme and profile live in the browser, so the first paint waits for them instead of flashing the defaults. */
export default function Page() {
  return useInBrowser() ? <Home /> : <div className="ambient" aria-hidden><span /><span /><span /><span /></div>;
}

function Home() {
  const { lang, role, name, company: typed, welcomed } = useSettings();
  const ws = useWorkspace();
  const company = ws.active === "own" ? ws.company : typed;
  const [ready, setReady] = useState(false); // it is known which company is on screen
  const dark = useDark();
  const [tab, setTab] = useState<Key>("overview");
  const [health, setHealth] = useState<Health | null>(null);
  const [down, setDown] = useState(false);
  const [panel, setPanel] = useState(false);
  const [version, setVersion] = useState(0); // a new role: reload what that role sees
  const [epoch, setEpoch] = useState(0); // the demo was restarted, or the API came back: reload everything

  useEffect(() => { applyTheme(dark); }, [dark]);
  useEffect(() => { document.documentElement.lang = lang; }, [lang]);
  useEffect(() => listenToTaps(), []);
  useEffect(() => {
    const deep = new URLSearchParams(window.location.search).get("tab") as Key | null;
    // eslint-disable-next-line react-hooks/set-state-in-effect -- the address bar is only known in the browser
    if (deep && TABS.includes(deep)) setTab(deep);
  }, []);

  // Asks the API how it is; while it does not answer, keeps trying and recovers by itself.
  useEffect(() => {
    let timer = 0, failed = false, alive = true;
    const check = () => Promise.all([get<Health>("/api/health"), get<Workspace>("/api/workspace")]).then(([h, w]) => {
      if (!alive) return;
      setWorkspace(w);
      setReady(true);
      setHealth(h);
      setDown(false);
      if (failed) setEpoch((e) => e + 1);
      failed = false;
      timer = window.setTimeout(check, 30_000);
    }).catch(() => {
      if (!alive) return;
      failed = true;
      setDown(true);
      timer = window.setTimeout(check, 3_000);
    });
    void check();
    return () => { alive = false; window.clearTimeout(timer); };
  }, []);

  // A site manager of the other company does not exist in this one.
  useEffect(() => { if (ready && !ws.roles.includes(role)) setSettings({ role: "ap_clerk" }); }, [ready, ws, role]);

  const go = (k: Key) => {
    if (k === tab) return;
    setTab(k);
    window.scrollTo({ top: 0 });
    if (WITH_CHARTS.includes(k)) play("rise");
  };
  const changeRole = (r: string) => { setSettings({ role: r }); setVersion((v) => v + 1); };
  const flip = (e: React.MouseEvent<HTMLButtonElement>) => {
    const b = e.currentTarget.getBoundingClientRect();
    switchTheme(dark ? "light" : "dark", { x: b.left + b.width / 2, y: b.top + b.height / 2 });
  };
  const firstName = name.trim().split(/\s+/)[0];
  const today = new Date(`${ws.today}T12:00:00`).toLocaleDateString(lang === "es" ? "es-CO" : "en-US", { weekday: "long", month: "long", day: "numeric" });

  return (
    <>
      <div className="ambient" aria-hidden><span /><span /><span /><span /></div>
      <div className="mx-auto flex min-h-screen max-w-[1480px] gap-6 px-4 py-4 sm:px-5 sm:py-5">
        <aside className="glass sticky top-5 hidden h-[calc(100vh-2.5rem)] w-60 shrink-0 flex-col overflow-y-auto p-4 md:flex">
          <div className="mb-5 flex items-center gap-3 px-2 pt-1">
            <span className="brand-mark h-9 w-9 shrink-0 rounded-[11px]" aria-hidden />
            <div className="min-w-0 leading-tight">
              <div className="text-[15px] font-semibold tracking-tight">P2P Copilot</div>
              <div className="truncate text-[11px] text-[var(--ink-2)]">{company}</div>
            </div>
          </div>
          <nav className="space-y-0.5">
            {TABS.map((k) => (
              <button key={k} onClick={() => go(k)} aria-current={tab === k ? "page" : undefined}
                className={`flex w-full items-center gap-3 rounded-[14px] px-3 py-2 text-left text-[14px] transition-all duration-200 ${
                  tab === k ? "glass-strong font-semibold text-[var(--accent)]" : "text-[var(--ink-2)] hover:bg-[var(--surface)] hover:text-[var(--ink)]"}`}>
                <Icon k={k} />{t(k, lang)}
              </button>
            ))}
          </nav>
          <div className="mt-auto space-y-2 pt-4">
            <div className="rounded-[16px] bg-[var(--surface)] p-3 text-[11px] text-[var(--ink-2)]">
              <div className="flex items-center gap-2">
                <span className={`dot ${health?.ollama ? "live-dot" : ""}`} style={{ background: health ? (health.ollama ? "var(--good)" : "var(--critical)") : "var(--axis)" }} />
                <span className="font-medium text-[var(--ink)]">{health && !health.ollama ? L(lang, "AI is off (open Ollama)", "IA apagada (abre Ollama)") : health?.llm_model ?? "…"}</span>
              </div>
              <p className="mt-1.5 leading-snug">{t("localOnly", lang)}</p>
            </div>
            <button data-sound="none" onClick={() => setPanel(true)} aria-label={L(lang, "Profile and settings", "Perfil y ajustes")}
              className="flex w-full items-center gap-3 rounded-[16px] p-2 text-left transition-colors hover:bg-[var(--surface-strong)]">
              <Avatar size={34} />
              <span className="min-w-0 flex-1 leading-tight">
                <span className="block truncate text-[13px] font-semibold">{name.trim() || L(lang, "Your profile", "Tu perfil")}</span>
                <span className="block truncate text-[11px] text-[var(--ink-2)]">{roleName(role, lang)}</span>
              </span>
            </button>
          </div>
        </aside>

        <main className="min-w-0 flex-1 pb-10">
          <div className="wordmark" role="img" aria-label="Riaño Intelligence">
            <span aria-hidden>R<b>IA</b>ÑO</span> <span aria-hidden className="wordmark-2">INTELLIGENCE</span>
          </div>
          <header className="mb-6 flex flex-wrap items-end justify-between gap-4 pt-2">
            <div className="min-w-0">
              <div className="eyebrow mb-1">{firstName ? `${L(lang, "Hello", "Hola")}, ${firstName} · ${today}` : today}</div>
              <h1 className="large-title">{t(tab, lang)}</h1>
            </div>
            <div className="flex flex-wrap items-center gap-2.5">
              <select aria-label={t("actingAs", lang)} title={t("actingAs", lang)} value={role} onChange={(e) => changeRole(e.target.value)} className="btn max-w-[15rem] cursor-pointer py-1.5">
                {ws.roles.map((r) => <option key={r} value={r}>{roleName(r, lang)}</option>)}
              </select>
              <div className="seg" role="group" aria-label={L(lang, "Language", "Idioma")}>
                {(["es", "en"] as Lang[]).map((l) => (
                  <button key={l} aria-pressed={lang === l} onClick={() => setSettings({ lang: l })}>{l.toUpperCase()}</button>
                ))}
              </div>
              <button className="icon-btn" data-sound={dark ? "day" : "night"} onClick={flip}
                aria-label={dark ? L(lang, "Switch to day mode", "Pasar a modo día") : L(lang, "Switch to night mode", "Pasar a modo noche")}
                title={dark ? L(lang, "Day mode", "Modo día") : L(lang, "Night mode", "Modo noche")}><Icon k={dark ? "sun" : "moon"} /></button>
              <button data-sound="none" onClick={() => setPanel(true)} className="rounded-full" title={L(lang, "Profile and settings", "Perfil y ajustes")} aria-label={L(lang, "Settings", "Ajustes")}><Avatar size={35} /></button>
            </div>
            <nav className="-mx-1 flex w-full gap-1 overflow-x-auto px-1 pb-1 md:hidden">
              {TABS.map((k) => (
                <button key={k} onClick={() => go(k)} aria-current={tab === k ? "page" : undefined} className={`chip whitespace-nowrap !py-1.5 ${tab === k ? "!text-[var(--accent)]" : ""}`}>{t(k, lang)}</button>
              ))}
            </nav>
          </header>

          {down && (
            <div role="alert" className="card mb-6 flex items-center gap-3 p-4 text-sm">
              <span className="dot" style={{ background: "var(--critical)" }} />
              {L(lang, "The app's engine is not answering. If you just opened it, wait a few seconds; otherwise open P2P Copilot again. Retrying…",
                "El motor de la app no responde. Si acabas de abrirla, espera unos segundos; si no, vuelve a abrir P2P Copilot. Reintentando…")}
            </div>
          )}

          {/* These two stay alive while hidden: a conversation or a PDF being read is not lost by changing tabs. */}
          {(ready || down) && <div key={`keep-${epoch}-${ws.active}-${ws.company}`}>
            <div hidden={tab !== "copilot"}><Copilot lang={lang} /></div>
            <div hidden={tab !== "invoices"}><Invoices lang={lang} active={tab === "invoices"} /></div>
          </div>}
          {(ready || down) && <div key={`${tab}-${version}-${epoch}-${tab === "data" ? "" : ws.active + ws.company}`} className="fade-in">
            {tab === "overview" && !welcomed && ws.active === "demo" && <div className="mb-6"><Welcome lang={lang} onOpen={go} /></div>}
            {tab === "overview" && (ws.active === "own" ? <OwnOverview lang={lang} onOpen={go} /> : <Overview lang={lang} onOpen={go} />)}
            {tab === "data" && <MyData lang={lang} onOpen={go} />}
            {tab === "reports" && <Reports lang={lang} />}
            {tab === "planning" && <Planning lang={lang} />}
            {tab === "approvals" && <Approvals lang={lang} user={role} />}
            {tab === "documents" && <Documents lang={lang} />}
            {tab === "public" && <PublicMarket lang={lang} />}
            {tab === "audit" && <Audit lang={lang} />}
          </div>}
        </main>
      </div>
      <SettingsPanel open={panel} onClose={() => setPanel(false)} onRole={changeRole} onReset={() => setEpoch((e) => e + 1)} />
    </>
  );
}

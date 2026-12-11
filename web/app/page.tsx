"use client";
import { useEffect, useState } from "react";

import { get } from "@/lib/api";
import { Key, Lang, t } from "@/lib/i18n";
import Overview from "@/components/Overview";
import Invoices from "@/components/Invoices";
import Planning from "@/components/Planning";
import Approvals from "@/components/Approvals";
import Copilot from "@/components/Copilot";
import Documents from "@/components/Documents";
import Audit from "@/components/Audit";
import PublicMarket from "@/components/PublicMarket";

const TABS: Key[] = ["overview", "copilot", "invoices", "planning", "approvals", "documents", "public", "audit"];

const ICONS: Record<string, string> = {
  overview: "M4 13h6V4H4v9Zm0 7h6v-5H4v5Zm10 0h6v-9h-6v9Zm0-16v5h6V4h-6Z",
  copilot: "M12 3l1.9 4.6L18.5 9.5l-4.6 1.9L12 16l-1.9-4.6L5.5 9.5l4.6-1.9L12 3Zm6 11 .9 2.1 2.1.9-2.1.9L18 20l-.9-2.1L15 17l2.1-.9L18 14Z",
  invoices: "M7 3h7l5 5v13H7V3Zm7 0v5h5M10 12h6M10 16h6",
  planning: "M4 19h16M6 16l4-5 3 3 5-7",
  approvals: "M5 12l4 4 10-10",
  documents: "M6 3h9l3 3v15H6V3Zm3 6h6M9 13h6M9 17h4",
  public: "M3 10l9-6 9 6M5 10v9h14v-9M9 19v-5h6v5",
  audit: "M12 7v5l3 2M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18Z",
};

function Icon({ k }: { k: string }) {
  return (
    <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7"
      strokeLinecap="round" strokeLinejoin="round" aria-hidden><path d={ICONS[k]} /></svg>
  );
}

type Health = { ollama: boolean; llm_model: string; invoices: number };

export default function Home() {
  const [tab, setTab] = useState<Key>("overview");
  const [lang, setLang] = useState<Lang>("en");
  const [user, setUser] = useState("ap_clerk");
  const [users, setUsers] = useState<{ id: string; name: string }[]>([]);
  const [health, setHealth] = useState<Health | null>(null);
  const [apiDown, setApiDown] = useState(false);
  const [version, setVersion] = useState(0);

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- read persisted preferences once on mount
    setUser(localStorage.getItem("p2p-user") ?? "ap_clerk");
    const q = new URLSearchParams(window.location.search);
    setLang((q.get("lang") as Lang) ?? (localStorage.getItem("p2p-lang") as Lang) ?? "en");
    const deep = q.get("tab") as Key | null;
    if (deep && TABS.includes(deep)) setTab(deep);
    get<{ id: string; name: string }[]>("/api/users").then(setUsers).catch(() => setApiDown(true));
    get<Health>("/api/health").then(setHealth).catch(() => setApiDown(true));
  }, []);

  const changeUser = (u: string) => { localStorage.setItem("p2p-user", u); setUser(u); setVersion((v) => v + 1); };
  const changeLang = (l: Lang) => { localStorage.setItem("p2p-lang", l); setLang(l); };

  return (
    <>
      <div className="ambient" aria-hidden><span /><span /><span /><span /></div>
      <div className="mx-auto flex min-h-screen max-w-[1480px] gap-6 px-5 py-5">
        <aside className="glass sticky top-5 hidden h-[calc(100vh-2.5rem)] w-60 shrink-0 flex-col p-4 md:flex">
          <div className="mb-7 flex items-center gap-3 px-2 pt-1">
            <span className="brand-mark h-9 w-9 rounded-[11px]" aria-hidden />
            <div className="leading-tight">
              <div className="text-[15px] font-semibold tracking-tight">P2P Copilot</div>
              <div className="text-[11px] text-[var(--ink-3)]">Andina Home Retail</div>
            </div>
          </div>
          <nav className="space-y-1">
            {TABS.map((k) => (
              <button key={k} onClick={() => setTab(k)} aria-current={tab === k ? "page" : undefined}
                className={`flex w-full items-center gap-3 rounded-[14px] px-3 py-2.5 text-left text-[14px] transition-all duration-200 ${
                  tab === k ? "glass-strong font-semibold text-[var(--accent)]" : "text-[var(--ink-2)] hover:bg-[var(--surface)] hover:text-[var(--ink)]"}`}>
                <Icon k={k} />{t(k, lang)}
              </button>
            ))}
          </nav>
          <div className="mt-auto space-y-2 rounded-[16px] bg-[var(--surface)] p-3 text-[11px] text-[var(--ink-2)]">
            <div className="flex items-center gap-2">
              <span className={`dot ${health?.ollama ? "live-dot" : ""}`} style={{ background: health?.ollama ? "var(--good)" : "var(--critical)" }} />
              <span className="font-medium text-[var(--ink)]">{health ? health.llm_model : "…"}</span>
              <span>· Ollama</span>
            </div>
            <p className="leading-snug">{t("localOnly", lang)}</p>
          </div>
        </aside>

        <main className="min-w-0 flex-1 pb-10">
          <header className="mb-6 flex flex-wrap items-end justify-between gap-4 pt-2">
            <div className="flex gap-1 overflow-x-auto md:hidden">
              {TABS.map((k) => (
                <button key={k} onClick={() => setTab(k)} className={`chip whitespace-nowrap ${tab === k ? "!text-[var(--accent)]" : ""}`}>{t(k, lang)}</button>
              ))}
            </div>
            <div className="hidden md:block">
              <div className="eyebrow mb-1">{new Date("2026-12-09T12:00:00").toLocaleDateString(lang === "es" ? "es-CO" : "en-US", { weekday: "long", month: "long", day: "numeric" })}</div>
              <h1 className="large-title">{t(tab, lang)}</h1>
            </div>
            <div className="flex items-center gap-3">
              <label className="text-xs text-[var(--ink-2)]" htmlFor="user">{t("actingAs", lang)}</label>
              <select id="user" value={user} onChange={(e) => changeUser(e.target.value)} className="btn cursor-pointer py-1.5">
                {users.map((u) => <option key={u.id} value={u.id}>{u.name}</option>)}
              </select>
              <div className="seg" role="group" aria-label="Language">
                {(["en", "es"] as Lang[]).map((l) => (
                  <button key={l} aria-pressed={lang === l} onClick={() => changeLang(l)}>{l.toUpperCase()}</button>
                ))}
              </div>
            </div>
          </header>

          {apiDown && (
            <div className="card mb-6 flex items-center gap-3 p-4 text-sm">
              <span className="dot" style={{ background: "var(--critical)" }} />
              The local API is not running. Start it with <code className="font-mono">python -m p2p.cli serve</code>.
            </div>
          )}

          <div key={`${tab}-${version}`} className="fade-in">
            {tab === "overview" && <Overview lang={lang} onOpen={setTab} />}
            {tab === "invoices" && <Invoices lang={lang} />}
            {tab === "planning" && <Planning lang={lang} />}
            {tab === "approvals" && <Approvals lang={lang} user={user} />}
            {tab === "copilot" && <Copilot lang={lang} />}
            {tab === "documents" && <Documents lang={lang} />}
            {tab === "public" && <PublicMarket lang={lang} />}
            {tab === "audit" && <Audit />}
          </div>
        </main>
      </div>
    </>
  );
}

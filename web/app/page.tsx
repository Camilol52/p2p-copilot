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

const TABS: Key[] = ["overview", "copilot", "invoices", "planning", "approvals", "documents", "audit"];

type Health = { ollama: boolean; llm_model: string; invoices: number };

export default function Home() {
  const [tab, setTab] = useState<Key>("overview");
  const [lang, setLang] = useState<Lang>("en");
  const [user, setUser] = useState("ap_clerk");
  const [users, setUsers] = useState<{ id: string; name: string }[]>([]);
  const [health, setHealth] = useState<Health | null>(null);
  const [apiDown, setApiDown] = useState(false);
  const [version, setVersion] = useState(0); // bump to refresh views after actions

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- read persisted preferences once on mount
    setUser(localStorage.getItem("p2p-user") ?? "ap_clerk");
    setLang((localStorage.getItem("p2p-lang") as Lang) ?? "en");
    get<{ id: string; name: string }[]>("/api/users").then(setUsers).catch(() => setApiDown(true));
    get<Health>("/api/health").then(setHealth).catch(() => setApiDown(true));
  }, []);

  const changeUser = (u: string) => {
    localStorage.setItem("p2p-user", u);
    setUser(u);
    setVersion((v) => v + 1);
  };
  const changeLang = (l: Lang) => {
    localStorage.setItem("p2p-lang", l);
    setLang(l);
  };

  return (
    <div className="mx-auto flex min-h-screen max-w-[1400px] gap-6 px-5 py-6">
      <aside className="sticky top-6 hidden h-[calc(100vh-3rem)] w-52 shrink-0 flex-col md:flex">
        <div className="mb-8 flex items-center gap-2.5 px-2">
          <span className="brand-mark h-7 w-7 rounded-lg" aria-hidden />
          <div className="leading-tight">
            <div className="text-sm font-semibold">P2P Copilot</div>
            <div className="text-[11px] text-[var(--ink-2)]">Andina Home Retail</div>
          </div>
        </div>
        <nav className="space-y-0.5">
          {TABS.map((k) => (
            <button
              key={k}
              onClick={() => setTab(k)}
              className={`w-full rounded-lg px-3 py-2 text-left text-sm transition ${tab === k ? "bg-[var(--surface)] font-medium shadow-[0_0_0_1px_var(--hairline)]" : "text-[var(--ink-2)] hover:text-[var(--ink)]"}`}
            >
              {t(k, lang)}
            </button>
          ))}
        </nav>
        <div className="mt-auto space-y-3 px-2 text-[11px] text-[var(--ink-2)]">
          <div className="flex items-center gap-1.5">
            <span className="dot" style={{ background: health?.ollama ? "var(--good)" : "var(--critical)" }} />
            {health ? `${health.llm_model} · Ollama` : "…"}
          </div>
          <p>{t("localOnly", lang)}</p>
        </div>
      </aside>

      <main className="min-w-0 flex-1">
        <header className="mb-6 flex flex-wrap items-center justify-between gap-3">
          <div className="flex gap-1 overflow-x-auto md:hidden">
            {TABS.map((k) => (
              <button key={k} onClick={() => setTab(k)} className={`chip whitespace-nowrap ${tab === k ? "font-medium !text-[var(--ink)]" : ""}`}>
                {t(k, lang)}
              </button>
            ))}
          </div>
          <h1 className="hidden text-xl font-semibold tracking-tight md:block">{t(tab, lang)}</h1>
          <div className="flex items-center gap-2">
            <label className="text-xs text-[var(--ink-2)]" htmlFor="user">{t("actingAs", lang)}</label>
            <select id="user" value={user} onChange={(e) => changeUser(e.target.value)} className="btn py-1">
              {users.map((u) => (
                <option key={u.id} value={u.id}>{u.name}</option>
              ))}
            </select>
            <div className="flex overflow-hidden rounded-lg border border-[var(--hairline)] text-xs">
              {(["en", "es"] as Lang[]).map((l) => (
                <button key={l} onClick={() => changeLang(l)} className={`px-2 py-1 ${lang === l ? "bg-[var(--ink)] text-[var(--surface)]" : ""}`}>
                  {l.toUpperCase()}
                </button>
              ))}
            </div>
          </div>
        </header>

        {apiDown && (
          <div className="card mb-6 p-4 text-sm" style={{ borderColor: "var(--critical)" }}>
            The local API is not running. Start it with <code className="font-mono">python -m p2p.cli serve</code>.
          </div>
        )}

        <div key={`${tab}-${version}`} className="fade-in">
          {tab === "overview" && <Overview lang={lang} />}
          {tab === "invoices" && <Invoices lang={lang} />}
          {tab === "planning" && <Planning lang={lang} />}
          {tab === "approvals" && <Approvals lang={lang} user={user} />}
          {tab === "copilot" && <Copilot lang={lang} />}
          {tab === "documents" && <Documents lang={lang} />}
          {tab === "audit" && <Audit />}
        </div>
      </main>
    </div>
  );
}

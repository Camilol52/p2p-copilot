"use client";
import { useEffect, useRef, useState } from "react";

import { post } from "@/lib/api";
import { Lang } from "@/lib/i18n";
import { AVATARS, DEFAULTS, setSettings, switchTheme, Theme, useSettings } from "@/lib/settings";
import { play } from "@/lib/sound";
import { L, message, roleName } from "@/lib/translate";
import { siteLabel, siteOr, useWorkspace } from "@/lib/workspace";

export function Avatar({ size = 36 }: { size?: number }) {
  const { name, color, role, lang } = useSettings();
  const initials = (name.trim() || roleName(role, lang)).split(/\s+/).slice(0, 2).map((w) => w[0]).join("").toUpperCase();
  return (
    <span aria-hidden className="inline-flex shrink-0 select-none items-center justify-center rounded-full font-semibold text-white shadow-sm"
      style={{ width: size, height: size, background: AVATARS[color], fontSize: size * 0.38 }}>{initials}</span>
  );
}

export function Switch({ on, onChange, label }: { on: boolean; onChange: (v: boolean) => void; label: string }) {
  return (
    <button type="button" role="switch" aria-checked={on} aria-label={label} data-sound="none" className="switch"
      onClick={() => onChange(!on)}><span /></button>
  );
}

function Group({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section>
      <h3 className="eyebrow mb-2 px-1">{title}</h3>
      <div className="divide-y divide-[var(--hairline)] rounded-[18px] bg-[var(--surface-strong)] px-4">{children}</div>
    </section>
  );
}
function Row({ label, children }: { label: string; children: React.ReactNode }) {
  return <div className="flex min-h-12 items-center justify-between gap-4 py-2 text-sm"><span className="shrink-0">{label}</span>{children}</div>;
}

export default function SettingsPanel({ open, onClose, onRole, onReset }: {
  open: boolean; onClose: () => void; onRole: (r: string) => void; onReset: () => void;
}) {
  const s = useSettings();
  const { lang } = s;
  const ws = useWorkspace();
  const company = ws.active === "own" ? ws.company : s.company;
  const ref = useRef<HTMLDialogElement>(null);
  const [confirm, setConfirm] = useState(false);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState("");

  useEffect(() => {
    const d = ref.current;
    if (!d) return;
    if (open && !d.open) { d.showModal(); play("open"); }
    if (!open && d.open) d.close();
  }, [open]);

  const close = () => { play("close"); setConfirm(false); setMsg(""); onClose(); };
  const reset = async () => {
    setBusy(true);
    try {
      const r = await post<{ invoices_removed: number; orders_removed: number }>("/api/demo/reset", {});
      setMsg(L(lang, `Done: ${r.invoices_removed} invoices are back in the inbox and ${r.orders_removed} orders were removed.`,
        `Listo: ${r.invoices_removed} facturas volvieron al buzón y se quitaron ${r.orders_removed} órdenes.`));
      play("success");
      onReset();
    } catch (e) {
      setMsg(message(String(e), lang));
      play("error");
    } finally { setBusy(false); setConfirm(false); }
  };

  return (
    <dialog ref={ref} className="sheet" aria-label={L(lang, "Settings", "Ajustes")}
      onCancel={(e) => { e.preventDefault(); close(); }} onClick={(e) => { if (e.target === ref.current) close(); }}>
      <div className="flex h-full flex-col">
        <header className="flex items-center justify-between px-6 pb-3 pt-6">
          <h2 className="text-xl font-bold tracking-tight">{L(lang, "Settings", "Ajustes")}</h2>
          <button className="btn btn-primary" data-sound="none" onClick={close}>{L(lang, "Done", "Listo")}</button>
        </header>
        <div className="flex-1 space-y-6 overflow-auto px-6 pb-8">
          <div className="flex flex-col items-center gap-3 pt-2">
            <Avatar size={76} />
            <div className="text-center leading-tight">
              <div className="font-semibold">{s.name.trim() || L(lang, "Your profile", "Tu perfil")}</div>
              <div className="mt-0.5 text-xs text-[var(--ink-2)]">{roleName(s.role, lang)} · {company}</div>
            </div>
            <div className="flex gap-2" role="group" aria-label={L(lang, "Avatar color", "Color del perfil")}>
              {AVATARS.map((bg, i) => (
                <button key={bg} aria-label={`${L(lang, "Color", "Color")} ${i + 1}`} aria-pressed={s.color === i} onClick={() => setSettings({ color: i })}
                  className="h-7 w-7 rounded-full transition-transform hover:scale-110" style={{ background: bg, outline: s.color === i ? "2px solid var(--accent)" : "none", outlineOffset: 2 }} />
              ))}
            </div>
          </div>

          <Group title={L(lang, "Profile", "Perfil")}>
            <Row label={L(lang, "Name", "Nombre")}>
              <input className="plain" aria-label={L(lang, "Name", "Nombre")} maxLength={40} value={s.name} placeholder={L(lang, "Your name", "Tu nombre")} onChange={(e) => setSettings({ name: e.target.value })} />
            </Row>
            <Row label={L(lang, "Role", "Cargo")}>
              <select className="plain" aria-label={L(lang, "Role", "Cargo")} value={s.role} onChange={(e) => onRole(e.target.value)}>
                {ws.roles.map((r) => <option key={r} value={r}>{roleName(r, lang)}</option>)}
              </select>
            </Row>
            <Row label={L(lang, "Company", "Empresa")}>
              <input className="plain" aria-label={L(lang, "Company", "Empresa")} maxLength={40} value={company} readOnly={ws.active === "own"} placeholder={DEFAULTS.company} onChange={(e) => setSettings({ company: e.target.value })} />
            </Row>
            <Row label={L(lang, "My site", "Mi sede")}>
              <div className="seg flex-wrap justify-end">
                {ws.sites.map((x) => <button key={x.code} title={x[lang]} aria-pressed={siteOr(s.site) === x.code} onClick={() => setSettings({ site: x.code })}>{siteLabel(x, lang)}</button>)}
              </div>
            </Row>
          </Group>
          <p className="-mt-4 px-1 text-[11px] leading-snug text-[var(--ink-3)]">
            {L(lang, "The role decides what you may approve. Name, color and company only change how the app looks on this computer.",
              "El cargo decide qué puedes aprobar. El nombre, el color y la empresa solo cambian cómo se ve la app en este equipo.")}
          </p>

          <Group title={L(lang, "Appearance and language", "Apariencia e idioma")}>
            <Row label={L(lang, "Mode", "Modo")}>
              <div className="seg">
                {(["auto", "light", "dark"] as Theme[]).map((m) => (
                  <button key={m} aria-pressed={s.theme === m} data-sound={m === "dark" ? "night" : m === "light" ? "day" : "tap"}
                    onClick={() => switchTheme(m)}>
                    {{ auto: L(lang, "Auto", "Auto"), light: L(lang, "Day", "Día"), dark: L(lang, "Night", "Noche") }[m]}
                  </button>
                ))}
              </div>
            </Row>
            <Row label={L(lang, "Language", "Idioma")}>
              <div className="seg">
                {(["es", "en"] as Lang[]).map((l) => <button key={l} aria-pressed={lang === l} onClick={() => setSettings({ lang: l })}>{l === "es" ? "Español" : "English"}</button>)}
              </div>
            </Row>
          </Group>

          <Group title={L(lang, "Sound", "Sonido")}>
            <Row label={L(lang, "Interface sounds", "Sonidos de la app")}>
              <Switch on={s.sound} label={L(lang, "Interface sounds", "Sonidos de la app")}
                onChange={(v) => { if (!v) play("off"); setSettings({ sound: v }); if (v) play("on"); }} />
            </Row>
            <Row label={L(lang, "Volume", "Volumen")}>
              <input type="range" min={0} max={1} step={0.05} value={s.volume} disabled={!s.sound} className="slider" aria-label={L(lang, "Volume", "Volumen")}
                onChange={(e) => setSettings({ volume: Number(e.target.value) })} onPointerUp={() => play("notify")} onKeyUp={() => play("notify")} />
            </Row>
          </Group>

          <Group title="Demo">
            <div className="py-3 text-sm">
              <div className="flex items-center justify-between gap-4">
                <span>{L(lang, "Restart the demo", "Reiniciar la demo")}</span>
                {!confirm && <button className="btn" onClick={() => { setConfirm(true); setMsg(""); }}>{L(lang, "Restart", "Reiniciar")}</button>}
              </div>
              <p className="mt-1 text-xs text-[var(--ink-2)]">
                {L(lang, "Puts the new invoices back in the inbox and removes the orders and uploads you created.",
                  "Devuelve las facturas nuevas al buzón y quita las órdenes y archivos que creaste.")}
              </p>
              {confirm && (
                <div className="mt-3 flex gap-2">
                  <button className="btn btn-danger" disabled={busy} onClick={reset}>{busy ? "…" : L(lang, "Yes, restart", "Sí, reiniciar")}</button>
                  <button className="btn" disabled={busy} onClick={() => setConfirm(false)}>{L(lang, "Cancel", "Cancelar")}</button>
                </div>
              )}
              {msg && <p role="status" className="mt-2 text-xs">{msg}</p>}
            </div>
          </Group>
        </div>
      </div>
    </dialog>
  );
}

import { useSyncExternalStore } from "react";

import type { Lang } from "./i18n";
import { darkQuery, KEY } from "./theme";

export type Theme = "auto" | "light" | "dark";
export type Settings = {
  theme: Theme; lang: Lang; sound: boolean; volume: number;
  name: string; color: number; role: string; company: string; site: string;
};

export const SITES = ["BOG", "MDE", "MEX"];
export const AVATARS = [
  "linear-gradient(135deg,#5ac8fa,#0a84ff)", "linear-gradient(135deg,#bf8cff,#7d4be0)",
  "linear-gradient(135deg,#ff9f7a,#e0455e)", "linear-gradient(135deg,#6fdcae,#128a6a)",
  "linear-gradient(135deg,#ffd166,#e58a1f)", "linear-gradient(135deg,#8e93a0,#3d414c)",
];
export const DEFAULTS: Settings = {
  theme: "auto", lang: "en", sound: true, volume: 0.4,
  name: "", color: 0, role: "ap_clerk", company: "Andina Home Retail", site: "BOG",
};

let cache: Settings | null = null;
const listeners = new Set<() => void>();

/** Preferences live only in this browser. Anything unexpected in storage falls back to the default. */
function read(): Settings {
  let saved: Partial<Settings> = {};
  try { saved = JSON.parse(localStorage.getItem(KEY) ?? "{}") ?? {}; } catch {}
  const s = { ...DEFAULTS, lang: navigator.language?.startsWith("es") ? "es" : "en", ...saved } as Settings;
  if (!["auto", "light", "dark"].includes(s.theme)) s.theme = "auto";
  const q = new URLSearchParams(window.location.search).get("lang");
  if (q === "es" || q === "en") s.lang = q;
  if (s.lang !== "es" && s.lang !== "en") s.lang = "en";
  if (!SITES.includes(s.site)) s.site = "BOG";
  if (!(s.volume >= 0 && s.volume <= 1)) s.volume = DEFAULTS.volume;
  if (!AVATARS[s.color]) s.color = 0;
  return s;
}

export function getSettings(): Settings {
  if (typeof window === "undefined") return DEFAULTS;
  return (cache ??= read());
}

export function setSettings(patch: Partial<Settings>) {
  cache = { ...getSettings(), ...patch };
  try { localStorage.setItem(KEY, JSON.stringify(cache)); } catch {}
  listeners.forEach((l) => l());
}

const subscribe = (l: () => void) => { listeners.add(l); return () => { listeners.delete(l); }; };
/** False in the prerendered page and during hydration, true afterwards. */
export const useInBrowser = () => useSyncExternalStore(() => () => {}, () => true, () => false);
export const useSettings = () => useSyncExternalStore(subscribe, getSettings, () => DEFAULTS);

const subscribeDark = (l: () => void) => {
  const m = window.matchMedia(darkQuery);
  m.addEventListener("change", l);
  return () => m.removeEventListener("change", l);
};
/** The theme in effect, following the system while the preference is "auto". */
export function useDark(): boolean {
  const { theme } = useSettings();
  const system = useSyncExternalStore(subscribeDark, () => window.matchMedia(darkQuery).matches, () => false);
  return theme === "auto" ? system : theme === "dark";
}

export function applyTheme(dark: boolean) {
  document.documentElement.dataset.theme = dark ? "dark" : "light";
}

/** Switch day/night with a circle that opens from where the person clicked. */
export function switchTheme(theme: Theme, at?: { x: number; y: number }) {
  const dark = theme === "auto" ? window.matchMedia(darkQuery).matches : theme === "dark";
  const apply = () => { applyTheme(dark); setSettings({ theme }); };
  const same = document.documentElement.dataset.theme === (dark ? "dark" : "light");
  if (same || !at || !document.startViewTransition || window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
    apply();
    return;
  }
  const r = Math.hypot(Math.max(at.x, innerWidth - at.x), Math.max(at.y, innerHeight - at.y));
  const vt = document.startViewTransition(apply);
  vt.ready.then(() => document.documentElement.animate(
    { clipPath: [`circle(0px at ${at.x}px ${at.y}px)`, `circle(${r}px at ${at.x}px ${at.y}px)`] },
    { duration: 600, easing: "cubic-bezier(0.4, 0, 0.2, 1)", pseudoElement: "::view-transition-new(root)" },
  )).catch(() => {});
}

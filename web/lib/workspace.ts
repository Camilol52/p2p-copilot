// Which company is on screen: the built-in demo or the one the person loaded. The API decides; this only remembers it.
import { useSyncExternalStore } from "react";

import type { Lang } from "./i18n";

export type Site = { code: string; en: string; es: string };
type Company = { company: string; currency: string; today: string; sites: Site[]; first?: string };
export type Workspace = Company & { active: "demo" | "own"; own: Company | null; per_usd: Record<string, number>; roles: string[]; currencies: string[] };

const DEMO: Workspace = {
  active: "demo", company: "Andina Home Retail", currency: "USD", today: "2026-12-09", own: null, per_usd: {}, currencies: ["COP", "USD", "MXN", "EUR"],
  sites: [{ code: "BOG", en: "Bogotá", es: "Bogotá" }, { code: "MDE", en: "Medellín", es: "Medellín" }, { code: "MEX", en: "Mexico City", es: "Ciudad de México" }],
  roles: ["ap_clerk", "head_of_procurement", "cfo", "site_manager.bog", "site_manager.mde", "site_manager.mex"],
};
let cache = DEMO;
const listeners = new Set<() => void>();

export const getWorkspace = () => cache;
export function setWorkspace(w: Workspace) {
  if (JSON.stringify(w) === JSON.stringify(cache)) return;
  cache = w;
  listeners.forEach((l) => l());
}
export const useWorkspace = () => useSyncExternalStore((l) => { listeners.add(l); return () => { listeners.delete(l); }; }, getWorkspace, () => DEMO);

export const siteName = (code: string, lang: Lang) => cache.sites.find((s) => s.code.toLowerCase() === code.toLowerCase())?.[lang] ?? code;
/** The site the person prefers, or the first one when that site is not in this company. */
export const siteOr = (code: string) => (cache.sites.some((s) => s.code === code) ? code : cache.sites[0]?.code ?? "");
/** Demo sites are known by their airport code; a person's own sites by the name they gave them. */
export const siteLabel = (s: Site, lang: Lang) => (cache.active === "demo" ? s.code : s[lang]);

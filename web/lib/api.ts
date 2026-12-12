import { useEffect, useState } from "react";

import { getSettings } from "./settings";
import { getWorkspace } from "./workspace";

// Calls the local FastAPI backend directly (it only listens on 127.0.0.1).
export const API = process.env.NEXT_PUBLIC_API_URL ?? "http://127.0.0.1:8000";

export function currentUser(): string {
  return getSettings().role;
}

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

/** A file with things to fix: every problem comes explained in both languages. */
export class ApiProblems extends ApiError {
  constructor(status: number, public problems: { en: string; es: string }[]) {
    super(status, problems[0]?.en ?? "");
  }
}

async function handle<T>(r: Response): Promise<T> {
  if (!r.ok) {
    let msg = r.statusText;
    try {
      const j = await r.json();
      if (j.problems) throw new ApiProblems(r.status, j.problems);
      msg = j.detail ?? j.error ?? msg;
    } catch (e) { if (e instanceof ApiProblems) throw e; }
    throw new ApiError(r.status, typeof msg === "string" ? msg : JSON.stringify(msg));
  }
  return r.json() as Promise<T>;
}

export async function get<T>(path: string): Promise<T> {
  return handle<T>(await fetch(`${API}${path}`, { headers: { "X-User": currentUser() }, cache: "no-store" }));
}

export async function post<T>(path: string, body: unknown): Promise<T> {
  return handle<T>(
    await fetch(`${API}${path}`, {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-User": currentUser() },
      body: JSON.stringify(body),
    }),
  );
}

/** Asks the API for a file and saves it through the browser. */
export async function download(path: string, body: unknown, filename: string) {
  const r = await fetch(`${API}${path}`, {
    method: "POST", headers: { "Content-Type": "application/json", "X-User": currentUser() }, body: JSON.stringify(body),
  });
  if (!r.ok) return handle<never>(r);
  const url = URL.createObjectURL(await r.blob());
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 10_000);
}

export async function upload<T>(path: string, file: File, fields: Record<string, string> = {}): Promise<T> {
  const fd = new FormData();
  fd.append("file", file);
  Object.entries(fields).forEach(([k, v]) => fd.append(k, v));
  return handle<T>(await fetch(`${API}${path}`, { method: "POST", headers: { "X-User": currentUser() }, body: fd }));
}

// Numbers follow the interface language: 1,234.5 in English, 1.234,5 in Spanish (Colombia).
const es = () => getSettings().lang === "es";
const num = (v: number, min: number, max = min) =>
  v.toLocaleString(es() ? "es-CO" : "en-US", { minimumFractionDigits: min, maximumFractionDigits: max });

export const fmtNum = (v: number | null | undefined, digits = 0) => (v == null ? "—" : num(v, digits));
/** Totals: dollars in the demo, the company's own currency otherwise. */
export const fmtTotal = (v: number | null | undefined, digits = 0) => (v == null ? "—" : `${getWorkspace().currency} ${num(v, digits)}`);
export const fmtMoney = (v: number | null | undefined, cur: string) => (v == null ? "—" : `${cur} ${num(v, 2)}`);
export const fmtPct = (ratio: number, digits = 1) => `${num(ratio * 100, digits)}${es() ? "\u00a0" : ""}%`;

/** Short scale in English (T, B, M); in Spanish a "billón" is a million millions, so units are spelled to avoid mistakes. */
export function fmtShort(v: number) {
  const [T, B, M, K] = es() ? [" bill.", " mil M", " M", " mil"] : ["T", "B", "M", "K"];
  if (v >= 1e12) return num(v / 1e12, 0, 2) + T;
  if (v >= 1e9) return num(v / 1e9, 0, 1) + B;
  if (v >= 1e6) return num(v / 1e6, 0, 1) + M;
  if (v >= 1e4) return num(v / 1e3, 0) + K;
  return num(v, 0);
}
export const fmtCOP = (v: number | null | undefined) => (v == null ? "—" : `COP ${v >= 1e6 ? fmtShort(v) : num(v, 0)}`);

/** Subscribes to the API's Server-Sent Events stream; returns the latest snapshot and connection state. */
export function useLive<T>(path = "/api/live") {
  const [data, setData] = useState<T | null>(null);
  const [connected, setConnected] = useState(false);
  useEffect(() => {
    const es = new EventSource(`${API}${path}`);
    es.onopen = () => setConnected(true);
    es.onerror = () => setConnected(false);
    es.onmessage = (e) => { setData(JSON.parse(e.data)); setConnected(true); };
    return () => es.close();
  }, [path]);
  return { data, connected };
}

// Calls the local FastAPI backend directly (it only listens on 127.0.0.1).
export const API = process.env.NEXT_PUBLIC_API_URL ?? "http://127.0.0.1:8000";

export function currentUser(): string {
  if (typeof window === "undefined") return "ap_clerk";
  return localStorage.getItem("p2p-user") ?? "ap_clerk";
}

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

async function handle<T>(r: Response): Promise<T> {
  if (!r.ok) {
    let msg = r.statusText;
    try {
      const j = await r.json();
      msg = j.detail ?? j.error ?? msg;
    } catch {}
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

export async function upload<T>(path: string, file: File): Promise<T> {
  const fd = new FormData();
  fd.append("file", file);
  return handle<T>(await fetch(`${API}${path}`, { method: "POST", headers: { "X-User": currentUser() }, body: fd }));
}

export const fmtUSD = (v: number | null | undefined, digits = 0) =>
  v == null ? "—" : `USD ${v.toLocaleString("en-US", { maximumFractionDigits: digits, minimumFractionDigits: digits })}`;

export const fmtNum = (v: number | null | undefined, digits = 0) =>
  v == null ? "—" : v.toLocaleString("en-US", { maximumFractionDigits: digits, minimumFractionDigits: digits });

export const fmtMoney = (v: number | null | undefined, cur: string) =>
  v == null ? "—" : `${cur} ${v.toLocaleString("en-US", { maximumFractionDigits: 2, minimumFractionDigits: 2 })}`;

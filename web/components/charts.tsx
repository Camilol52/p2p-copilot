"use client";
// Dependency-free SVG charts following the data-viz method: one series hue, thin marks with 4px rounded data ends,
// hairline grid, hover tooltip on every mark, a table view for every chart, and motion that explains (marks grow in,
// numbers count to their new value when live data changes). Text is sized in CSS pixels, never scaled with the SVG.
import { useEffect, useRef, useState } from "react";

import { fmtNum, fmtPct, fmtShort } from "@/lib/api";
import { t } from "@/lib/i18n";
import { useSettings } from "@/lib/settings";
import { L } from "@/lib/translate";

const SERIES = "var(--series-1)";

/** Width of the container in CSS pixels, so SVG units = pixels. */
function useWidth(initial = 640) {
  const ref = useRef<HTMLDivElement>(null);
  const [w, setW] = useState(initial);
  useEffect(() => {
    if (!ref.current) return;
    const ro = new ResizeObserver(([e]) => setW(Math.max(60, Math.round(e.contentRect.width))));
    ro.observe(ref.current);
    return () => ro.disconnect();
  }, []);
  return [ref, w] as const;
}

/** Animates a number toward its latest value (used by live KPI tiles). */
export function useCountUp(target: number | null | undefined, ms = 900) {
  const [v, setV] = useState(target ?? 0);
  const shown = useRef(target ?? 0);
  useEffect(() => {
    if (target == null) return;
    const set = (x: number) => { shown.current = x; setV(x); };
    // A hidden tab pauses animation frames, and some people turn motion off: show the number at once.
    const still = document.hidden || window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    if (still) { set(target); return; }
    const start = performance.now(), a = shown.current, b = target;
    let raf = 0;
    const tick = (now: number) => {
      const p = Math.min(1, (now - start) / ms);
      set(a + (b - a) * (1 - Math.pow(1 - p, 3)));
      if (p < 1) raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    // If the frame never comes (tab hidden mid-way), land on the real value anyway.
    const safety = window.setTimeout(() => set(b), ms + 400);
    return () => { cancelAnimationFrame(raf); window.clearTimeout(safety); };
  }, [target, ms]);
  return v;
}

export function ChartCard({
  title, subtitle, table, children, action, className = "",
}: {
  title: string;
  subtitle?: string;
  table: { columns: string[]; rows: (string | number)[][] };
  children: React.ReactNode;
  action?: React.ReactNode;
  className?: string;
}) {
  const [showTable, setShowTable] = useState(false);
  const { lang } = useSettings();
  return (
    <section className={`card rise p-6 ${className}`}>
      <div className="mb-4 flex items-start justify-between gap-3">
        <div>
          <h3 className="text-[15px] font-semibold tracking-tight">{title}</h3>
          {subtitle && <p className="mt-0.5 text-xs text-[var(--ink-2)]">{subtitle}</p>}
        </div>
        <div className="flex items-center gap-2">
          {action}
          <button className="chip" onClick={() => setShowTable((v) => !v)} aria-pressed={showTable}>
            {t(showTable ? "chart" : "table", lang)}
          </button>
        </div>
      </div>
      {showTable ? (
        <div className="max-h-80 overflow-auto rounded-xl">
          <table className="data-table">
            <thead><tr>{table.columns.map((c) => <th key={c}>{c}</th>)}</tr></thead>
            <tbody>
              {table.rows.map((r, i) => <tr key={i}>{r.map((v, j) => <td key={j}>{v}</td>)}</tr>)}
            </tbody>
          </table>
        </div>
      ) : children}
    </section>
  );
}

function Tip({ children, x, y }: { children: React.ReactNode; x: number; y: number }) {
  return (
    <div className="glass-strong pointer-events-none absolute z-20 rounded-xl px-3 py-2 text-xs"
      style={{ left: x + 14, top: y - 10 }}>
      {children}
    </div>
  );
}

/** Horizontal bars: label + bar + value at the tip. Bars grow in, staggered. */
export function HBar({ data, format, labelWidth = "11rem" }: {
  data: { label: string; value: number; note?: string }[]; format: (v: number) => string; labelWidth?: string;
}) {
  const [hover, setHover] = useState<{ i: number; x: number; y: number } | null>(null);
  const max = Math.max(...data.map((d) => d.value), 1);
  return (
    <div className="relative" onMouseLeave={() => setHover(null)}>
      <div className="space-y-2.5">
        {data.map((d, i) => (
          <div key={d.label} className="grid items-center gap-3" style={{ gridTemplateColumns: `minmax(0,${labelWidth}) 1fr` }}
            onMouseMove={(e) => {
              const r = (e.currentTarget.parentElement as HTMLElement).getBoundingClientRect();
              setHover({ i, x: e.clientX - r.left, y: e.clientY - r.top });
            }}>
            <span className="truncate text-xs text-[var(--ink-2)]" title={d.label}>{d.label}</span>
            <div className="flex items-center gap-2">
              <div className="bar-grow h-[14px] rounded-r-[4px] rounded-l-[2px] transition-opacity"
                style={{ width: `${(d.value / max) * 72}%`, minWidth: 2, background: SERIES,
                  opacity: hover && hover.i !== i ? 0.45 : 1, animationDelay: `${i * 45}ms` }} />
              <span className="whitespace-nowrap text-xs font-medium tabular-nums">{format(d.value)}</span>
            </div>
          </div>
        ))}
      </div>
      {hover && (
        <Tip x={hover.x} y={hover.y}>
          <strong className="tabular-nums">{format(data[hover.i].value)}</strong> · {data[hover.i].label}
          {data[hover.i].note && <div className="text-[var(--ink-2)]">{data[hover.i].note}</div>}
        </Tip>
      )}
    </div>
  );
}

/** Vertical columns over time; columns rise in. */
export function Columns({ data, format, height = 200 }: { data: { label: string; value: number }[]; format: (v: number) => string; height?: number }) {
  const [hover, setHover] = useState<number | null>(null);
  const [ref, W] = useWidth();
  const H = height, pad = { l: 44, r: 8, t: 12, b: 24 };
  const nice = niceMax(Math.max(...data.map((d) => d.value), 1));
  const bw = (W - pad.l - pad.r) / Math.max(1, data.length);
  const barW = Math.min(28, bw * 0.55);
  const y = (v: number) => pad.t + (H - pad.t - pad.b) * (1 - v / nice);
  const every = Math.ceil(data.length / Math.max(1, Math.floor(W / 70)));
  return (
    <div className="relative" ref={ref}>
      <svg viewBox={`0 0 ${W} ${H}`} width={W} height={H} className="block" role="img" onMouseLeave={() => setHover(null)}>
        {[0, nice / 2, nice].map((tk) => (
          <g key={tk}>
            <line x1={pad.l} x2={W - pad.r} y1={y(tk)} y2={y(tk)} stroke="var(--grid)" />
            <text x={pad.l - 8} y={y(tk) + 3} textAnchor="end" className="fill-[var(--ink-3)] text-[10px] tabular-nums">{fmtShort(tk)}</text>
          </g>
        ))}
        {data.map((d, i) => {
          const x = pad.l + bw * i + (bw - barW) / 2;
          const top = y(d.value), h = Math.max(1, H - pad.b - top);
          return (
            <g key={d.label} onMouseEnter={() => setHover(i)}>
              <rect x={pad.l + bw * i} y={pad.t} width={bw} height={H - pad.t - pad.b} fill="transparent" />
              <path className="col-grow" style={{ animationDelay: `${i * 35}ms` }} d={roundedTop(x, top, barW, h, 4)}
                fill={SERIES} opacity={hover !== null && hover !== i ? 0.45 : 1} />
              {i % every === 0 && (
                <text x={x + barW / 2} y={H - 7} textAnchor="middle" className="fill-[var(--ink-3)] text-[10px]">{d.label}</text>
              )}
            </g>
          );
        })}
        <line x1={pad.l} x2={W - pad.r} y1={H - pad.b} y2={H - pad.b} stroke="var(--axis)" />
      </svg>
      {hover !== null && (
        <div className="glass-strong absolute right-2 top-0 rounded-xl px-3 py-1.5 text-xs">
          <strong className="tabular-nums">{format(data[hover].value)}</strong> · {data[hover].label}
        </div>
      )}
    </div>
  );
}

/** Smooth area over time with a soft gradient and a crosshair tooltip. Optional highlighted band. */
export function Area({ data, format, height = 220, band, tick = format }: {
  data: { label: string; value: number; note?: string }[]; format: (v: number) => string; height?: number;
  tick?: (v: number) => string; band?: { from: string; to: string; label: string };
}) {
  const [hover, setHover] = useState<number | null>(null);
  const [ref, W] = useWidth();
  if (!data.length) return <div ref={ref} className="h-[220px]" />;
  const H = height, pad = { l: 46, r: 12, t: 16, b: 24 };
  const nice = niceMax(Math.max(...data.map((d) => d.value), 1));
  const x = (i: number) => pad.l + ((W - pad.l - pad.r) * i) / Math.max(1, data.length - 1);
  const y = (v: number) => pad.t + (H - pad.t - pad.b) * (1 - v / nice);
  const pts = data.map((d, i) => [x(i), y(d.value)] as const);
  const line = smooth(pts);
  const area = `${line} L${x(data.length - 1)},${H - pad.b} L${x(0)},${H - pad.b} Z`;
  const gid = `g${Math.round(W)}${data.length}`;
  const bi = band ? [data.findIndex((d) => d.label === band.from), data.findIndex((d) => d.label === band.to)] : null;
  const every = Math.ceil(data.length / Math.max(1, Math.floor(W / 64)));
  return (
    <div className="relative" ref={ref}>
      <svg viewBox={`0 0 ${W} ${H}`} width={W} height={H} className="block" role="img"
        onMouseMove={(e) => {
          const r = (e.currentTarget as SVGSVGElement).getBoundingClientRect();
          const i = Math.round(((e.clientX - r.left - pad.l) / (W - pad.l - pad.r)) * (data.length - 1));
          setHover(i >= 0 && i < data.length ? i : null);
        }}
        onMouseLeave={() => setHover(null)}>
        <defs>
          <linearGradient id={gid} x1="0" x2="0" y1="0" y2="1">
            <stop offset="0%" stopColor="var(--series-1)" stopOpacity="0.32" />
            <stop offset="100%" stopColor="var(--series-1)" stopOpacity="0" />
          </linearGradient>
        </defs>
        {bi && bi[0] >= 0 && bi[1] >= 0 && (
          <g>
            <rect x={x(bi[0]) - 6} y={pad.t} width={Math.max(0, x(bi[1]) - x(bi[0]) + 12)} height={H - pad.t - pad.b}
              fill="var(--grid)" rx={8} />
            <text x={(x(bi[0]) + x(bi[1])) / 2} y={pad.t + 12} textAnchor="middle" className="fill-[var(--ink-2)] text-[10px]">{band!.label}</text>
          </g>
        )}
        {[0, nice / 2, nice].map((tk) => (
          <g key={tk}>
            <line x1={pad.l} x2={W - pad.r} y1={y(tk)} y2={y(tk)} stroke="var(--grid)" />
            <text x={pad.l - 8} y={y(tk) + 3} textAnchor="end" className="fill-[var(--ink-3)] text-[10px] tabular-nums">{tick(tk)}</text>
          </g>
        ))}
        <path d={area} fill={`url(#${gid})`} className="fade-in" />
        <path d={line} fill="none" stroke={SERIES} strokeWidth={2} strokeLinecap="round" className="draw" pathLength={1} />
        {data.map((d, i) => (i % every === 0 || i === data.length - 1) && (i === data.length - 1 || data.length - 1 - i >= every) && (
          <text key={d.label} x={x(i)} y={H - 7} textAnchor={i === 0 ? "start" : i === data.length - 1 ? "end" : "middle"}
            className="fill-[var(--ink-3)] text-[10px]">{d.label}</text>
        ))}
        {hover !== null && (
          <g>
            <line x1={x(hover)} x2={x(hover)} y1={pad.t} y2={H - pad.b} stroke="var(--axis)" />
            <circle cx={x(hover)} cy={y(data[hover].value)} r={5} fill={SERIES} stroke="var(--surface-solid)" strokeWidth={2} />
          </g>
        )}
      </svg>
      {hover !== null && (
        <div className="glass-strong absolute right-2 top-0 rounded-xl px-3 py-1.5 text-xs">
          <strong className="tabular-nums">{format(data[hover].value)}</strong> · {data[hover].label}
          {data[hover].note && <span className="text-[var(--ink-2)]"> · {data[hover].note}</span>}
        </div>
      )}
    </div>
  );
}

/** Weekly actuals (solid) + forecast (dashed, same hue) with a crosshair tooltip. */
export function ForecastLine({ history, forecast }: { history: { week: string; qty: number }[]; forecast: { week: string; qty: number }[] }) {
  const [hover, setHover] = useState<number | null>(null);
  const [ref, W] = useWidth();
  const { lang } = useSettings();
  const pts = [...history.map((h) => ({ ...h, kind: "actual" })), ...forecast.map((f) => ({ ...f, kind: "forecast" }))];
  if (!pts.length) return <div ref={ref}><p className="text-xs text-[var(--ink-2)]">—</p></div>;
  const H = 220, pad = { l: 44, r: 70, t: 14, b: 22 };
  const nice = niceMax(Math.max(...pts.map((p) => p.qty), 1));
  const x = (i: number) => pad.l + ((W - pad.l - pad.r) * i) / Math.max(1, pts.length - 1);
  const y = (v: number) => pad.t + (H - pad.t - pad.b) * (1 - v / nice);
  const nh = history.length;
  const hist = smooth(pts.slice(0, nh).map((p, k) => [x(k), y(p.qty)] as const));
  const fc = pts.slice(nh - 1).map((p, k) => `${k ? "L" : "M"}${x(nh - 1 + k)},${y(p.qty)}`).join(" ");
  return (
    <div className="relative" ref={ref}>
      <svg viewBox={`0 0 ${W} ${H}`} width={W} height={H} className="block" role="img"
        onMouseMove={(e) => {
          const r = (e.currentTarget as SVGSVGElement).getBoundingClientRect();
          const i = Math.round(((e.clientX - r.left - pad.l) / (W - pad.l - pad.r)) * (pts.length - 1));
          setHover(i >= 0 && i < pts.length ? i : null);
        }}
        onMouseLeave={() => setHover(null)}>
        <rect x={x(nh - 1)} y={pad.t} width={Math.max(0, x(pts.length - 1) - x(nh - 1))} height={H - pad.t - pad.b} fill="var(--series-1-soft)" rx={6} />
        {[0, nice / 2, nice].map((tk) => (
          <g key={tk}>
            <line x1={pad.l} x2={W - pad.r} y1={y(tk)} y2={y(tk)} stroke="var(--grid)" />
            <text x={pad.l - 8} y={y(tk) + 3} textAnchor="end" className="fill-[var(--ink-3)] text-[10px] tabular-nums">{fmtShort(tk)}</text>
          </g>
        ))}
        <path d={hist} fill="none" stroke={SERIES} strokeWidth={2} strokeLinejoin="round" strokeLinecap="round" className="draw" pathLength={1} />
        <path d={fc} fill="none" stroke={SERIES} strokeWidth={2} strokeDasharray="6 4" strokeLinecap="round" />
        <text x={x(nh - 1) - 6} y={pad.t + 12} textAnchor="end" className="fill-[var(--ink-3)] text-[10px]">{L(lang, "actual", "real")}</text>
        <text x={x(pts.length - 1) + 8} y={y(pts[pts.length - 1].qty) + 3} className="fill-[var(--ink)] text-[10px] font-medium">{L(lang, "forecast", "pronóstico")}</text>
        {hover !== null && (
          <g>
            <line x1={x(hover)} x2={x(hover)} y1={pad.t} y2={H - pad.b} stroke="var(--axis)" />
            <circle cx={x(hover)} cy={y(pts[hover].qty)} r={5} fill={SERIES} stroke="var(--surface-solid)" strokeWidth={2} />
          </g>
        )}
        <line x1={pad.l} x2={W - pad.r} y1={H - pad.b} y2={H - pad.b} stroke="var(--axis)" />
      </svg>
      {hover !== null && (
        <div className="glass-strong absolute right-2 top-0 rounded-xl px-3 py-1.5 text-xs">
          <strong className="tabular-nums">{fmtNum(Math.round(pts[hover].qty))} {L(lang, "units", "unidades")}</strong> · {pts[hover].kind === "actual" ? L(lang, "actual", "real") : L(lang, "forecast", "pronóstico")} · {L(lang, "week of", "semana del")} {pts[hover].week.slice(0, 10)}
        </div>
      )}
    </div>
  );
}

/** Apple-style progress ring for a single share (0..1). Label and value are always printed: never color alone. */
export function Ring({ value, label, sub, size = 96, color = SERIES }: { value: number; label: string; sub?: string; size?: number; color?: string }) {
  const v = useCountUp(Math.max(0, Math.min(1, value)));
  const stroke = 10, r = (size - stroke) / 2, c = 2 * Math.PI * r;
  return (
    <div className="flex items-center gap-4">
      <svg width={size} height={size} viewBox={`0 0 ${size} ${size}`} role="img" aria-label={`${label}: ${fmtPct(value)}`}>
        <circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke="var(--grid)" strokeWidth={stroke} />
        {v > 0.002 && (
          <circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke={color} strokeWidth={stroke} strokeLinecap="round"
            strokeDasharray={`${c * v} ${c}`} transform={`rotate(-90 ${size / 2} ${size / 2})`} />
        )}
        <text x="50%" y="50%" dy="0.35em" textAnchor="middle" className="fill-[var(--ink)] text-[17px] font-semibold tabular-nums">
          {fmtPct(v, v < 0.1 ? 1 : 0)}
        </text>
      </svg>
      <div>
        <div className="text-sm font-semibold">{label}</div>
        {sub && <div className="mt-0.5 max-w-[14rem] text-xs text-[var(--ink-2)]">{sub}</div>}
      </div>
    </div>
  );
}

/** Tiny inline trend line for KPI tiles. */
export function Spark({ values, height = 34 }: { values: number[]; height?: number }) {
  const [ref, W] = useWidth(160);
  if (values.length < 2) return <div ref={ref} style={{ height }} />;
  const max = Math.max(...values), min = Math.min(...values);
  const x = (i: number) => (W * i) / (values.length - 1);
  const y = (v: number) => 3 + (height - 6) * (1 - (v - min) / Math.max(1e-9, max - min));
  const d = smooth(values.map((v, i) => [x(i), y(v)] as const));
  return (
    <div ref={ref}>
      <svg width={W} height={height} viewBox={`0 0 ${W} ${height}`} className="block" aria-hidden>
        <path d={`${d} L${W},${height} L0,${height} Z`} fill="var(--series-1-soft)" />
        <path d={d} fill="none" stroke={SERIES} strokeWidth={1.75} strokeLinecap="round" />
      </svg>
    </div>
  );
}

function smooth(p: readonly (readonly [number, number])[]) {
  if (p.length < 3) return p.map((q, i) => `${i ? "L" : "M"}${q[0]},${q[1]}`).join(" ");
  let d = `M${p[0][0]},${p[0][1]}`;
  for (let i = 0; i < p.length - 1; i++) {
    const p0 = p[Math.max(0, i - 1)], p1 = p[i], p2 = p[i + 1], p3 = p[Math.min(p.length - 1, i + 2)];
    const t = 0.18;
    const c1 = [p1[0] + (p2[0] - p0[0]) * t, p1[1] + (p2[1] - p0[1]) * t];
    const c2 = [p2[0] - (p3[0] - p1[0]) * t, p2[1] - (p3[1] - p1[1]) * t];
    d += ` C${c1[0]},${c1[1]} ${c2[0]},${c2[1]} ${p2[0]},${p2[1]}`;
  }
  return d;
}

function roundedTop(x: number, y: number, w: number, h: number, r: number) {
  const rr = Math.min(r, h, w / 2);
  return `M${x},${y + h} V${y + rr} Q${x},${y} ${x + rr},${y} H${x + w - rr} Q${x + w},${y} ${x + w},${y + rr} V${y + h} Z`;
}

function niceMax(v: number) {
  const p = Math.pow(10, Math.floor(Math.log10(v)));
  const m = v / p;
  return (m <= 1 ? 1 : m <= 2 ? 2 : m <= 5 ? 5 : 10) * p;
}

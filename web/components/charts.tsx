"use client";
// Small dependency-free SVG charts following the data-viz method: thin marks, 4px rounded data ends, hairline
// grid, one series per chart (no legend needed), hover tooltip on every mark, and a table view for each chart.
import { useEffect, useRef, useState } from "react";

/** Width of the container in CSS pixels, so SVG units = pixels and text never scales with the card. */
function useWidth(initial = 640) {
  const ref = useRef<HTMLDivElement>(null);
  const [w, setW] = useState(initial);
  useEffect(() => {
    if (!ref.current) return;
    const ro = new ResizeObserver(([e]) => setW(Math.max(240, Math.round(e.contentRect.width))));
    ro.observe(ref.current);
    return () => ro.disconnect();
  }, []);
  return [ref, w] as const;
}

const SERIES = "var(--series-1)";

function Tooltip({ x, y, children }: { x: number; y: number; children: React.ReactNode }) {
  return (
    <div
      className="pointer-events-none absolute z-10 rounded-lg border border-[var(--hairline)] bg-[var(--surface)] px-2.5 py-1.5 text-xs shadow-sm"
      style={{ left: x + 12, top: y - 8 }}
    >
      {children}
    </div>
  );
}

export function ChartCard({
  title,
  subtitle,
  table,
  children,
}: {
  title: string;
  subtitle?: string;
  table: { columns: string[]; rows: (string | number)[][] };
  children: React.ReactNode;
}) {
  const [showTable, setShowTable] = useState(false);
  return (
    <section className="card p-5">
      <div className="mb-3 flex items-start justify-between gap-3">
        <div>
          <h3 className="text-sm font-semibold">{title}</h3>
          {subtitle && <p className="text-xs text-[var(--ink-2)]">{subtitle}</p>}
        </div>
        <button className="chip" onClick={() => setShowTable((v) => !v)} aria-pressed={showTable}>
          {showTable ? "Chart" : "Table"}
        </button>
      </div>
      {showTable ? (
        <div className="max-h-72 overflow-auto">
          <table className="data-table">
            <thead>
              <tr>{table.columns.map((c) => <th key={c}>{c}</th>)}</tr>
            </thead>
            <tbody>
              {table.rows.map((r, i) => (
                <tr key={i}>{r.map((v, j) => <td key={j}>{v}</td>)}</tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        children
      )}
    </section>
  );
}

/** Horizontal bars: label column + bar + value at the tip. */
export function HBar({ data, format }: { data: { label: string; value: number; note?: string }[]; format: (v: number) => string }) {
  const [hover, setHover] = useState<{ i: number; x: number; y: number } | null>(null);
  const max = Math.max(...data.map((d) => d.value), 1);
  return (
    <div className="relative" onMouseLeave={() => setHover(null)}>
      <div className="space-y-2">
        {data.map((d, i) => (
          <div
            key={d.label}
            className="grid grid-cols-[minmax(0,10rem)_1fr] items-center gap-3"
            onMouseMove={(e) => {
              const r = (e.currentTarget.parentElement as HTMLElement).getBoundingClientRect();
              setHover({ i, x: e.clientX - r.left, y: e.clientY - r.top });
            }}
          >
            <span className="truncate text-xs text-[var(--ink-2)]" title={d.label}>{d.label}</span>
            <div className="flex items-center gap-2">
              <div className="h-4 rounded-r-[4px]" style={{ width: `${(d.value / max) * 72}%`, minWidth: 2, background: SERIES, opacity: hover && hover.i !== i ? 0.55 : 1 }} />
              <span className="whitespace-nowrap text-xs tabular-nums">{format(d.value)}</span>
            </div>
          </div>
        ))}
      </div>
      {hover && (
        <Tooltip x={hover.x} y={hover.y}>
          <strong className="tabular-nums">{format(data[hover.i].value)}</strong> · {data[hover.i].label}
          {data[hover.i].note && <div className="text-[var(--ink-2)]">{data[hover.i].note}</div>}
        </Tooltip>
      )}
    </div>
  );
}

/** Vertical columns over time. */
export function Columns({ data, format, height = 180 }: { data: { label: string; value: number }[]; format: (v: number) => string; height?: number }) {
  const [hover, setHover] = useState<number | null>(null);
  const [ref, W] = useWidth();
  const H = height, pad = { l: 44, r: 8, t: 10, b: 22 };
  const max = Math.max(...data.map((d) => d.value), 1);
  const nice = niceMax(max);
  const bw = (W - pad.l - pad.r) / data.length;
  const barW = Math.min(28, bw * 0.5);
  const y = (v: number) => pad.t + (H - pad.t - pad.b) * (1 - v / nice);
  const ticks = [0, nice / 2, nice];
  return (
    <div className="relative" ref={ref}>
      <svg viewBox={`0 0 ${W} ${H}`} width={W} height={H} className="block" role="img" onMouseLeave={() => setHover(null)}>
        {ticks.map((tk) => (
          <g key={tk}>
            <line x1={pad.l} x2={W - pad.r} y1={y(tk)} y2={y(tk)} stroke="var(--grid)" strokeWidth={1} />
            <text x={pad.l - 6} y={y(tk) + 3} textAnchor="end" className="fill-[var(--ink-2)] text-[10px] tabular-nums">{compact(tk)}</text>
          </g>
        ))}
        {data.map((d, i) => {
          const x = pad.l + bw * i + (bw - barW) / 2;
          const top = y(d.value), h = Math.max(1, H - pad.b - top);
          return (
            <g key={d.label} onMouseEnter={() => setHover(i)}>
              <rect x={pad.l + bw * i} y={pad.t} width={bw} height={H - pad.t - pad.b} fill="transparent" />
              <path d={roundedTop(x, top, barW, h, 4)} fill={SERIES} opacity={hover !== null && hover !== i ? 0.55 : 1} />
              {(i % Math.ceil(data.length / 8) === 0) && (
                <text x={x + barW / 2} y={H - 6} textAnchor="middle" className="fill-[var(--ink-2)] text-[10px]">{d.label}</text>
              )}
            </g>
          );
        })}
        <line x1={pad.l} x2={W - pad.r} y1={H - pad.b} y2={H - pad.b} stroke="var(--axis)" strokeWidth={1} />
      </svg>
      {hover !== null && (
        <div className="absolute right-2 top-0 rounded-lg border border-[var(--hairline)] bg-[var(--surface)] px-2.5 py-1.5 text-xs">
          <strong className="tabular-nums">{format(data[hover].value)}</strong> · {data[hover].label}
        </div>
      )}
    </div>
  );
}

/** Weekly actuals (solid) + forecast (dashed, same hue) with a crosshair tooltip. */
export function ForecastLine({ history, forecast }: { history: { week: string; qty: number }[]; forecast: { week: string; qty: number }[] }) {
  const [hover, setHover] = useState<number | null>(null);
  const [ref, width] = useWidth();
  const pts = [...history.map((h) => ({ ...h, kind: "actual" })), ...forecast.map((f) => ({ ...f, kind: "forecast" }))];
  if (!pts.length) return <div ref={ref}><p className="text-xs text-[var(--ink-2)]">—</p></div>;
  const W = width, H = 200, pad = { l: 44, r: 70, t: 12, b: 22 };
  const nice = niceMax(Math.max(...pts.map((p) => p.qty), 1));
  const x = (i: number) => pad.l + ((W - pad.l - pad.r) * i) / Math.max(1, pts.length - 1);
  const y = (v: number) => pad.t + (H - pad.t - pad.b) * (1 - v / nice);
  const path = (from: number, to: number) => pts.slice(from, to).map((p, k) => `${k ? "L" : "M"}${x(from + k)},${y(p.qty)}`).join(" ");
  const nh = history.length;
  return (
    <div className="relative" ref={ref}>
      <svg viewBox={`0 0 ${W} ${H}`} width={W} height={H} className="block" role="img"
        onMouseMove={(e) => {
          const r = (e.currentTarget as SVGSVGElement).getBoundingClientRect();
          const px = ((e.clientX - r.left) / r.width) * W;
          const i = Math.round(((px - pad.l) / (W - pad.l - pad.r)) * (pts.length - 1));
          setHover(i >= 0 && i < pts.length ? i : null);
        }}
        onMouseLeave={() => setHover(null)}>
        {[0, nice / 2, nice].map((tk) => (
          <g key={tk}>
            <line x1={pad.l} x2={W - pad.r} y1={y(tk)} y2={y(tk)} stroke="var(--grid)" />
            <text x={pad.l - 6} y={y(tk) + 3} textAnchor="end" className="fill-[var(--ink-2)] text-[10px] tabular-nums">{compact(tk)}</text>
          </g>
        ))}
        <path d={path(0, nh)} fill="none" stroke={SERIES} strokeWidth={2} strokeLinejoin="round" strokeLinecap="round" />
        <path d={path(nh - 1, pts.length)} fill="none" stroke={SERIES} strokeWidth={2} strokeDasharray="6 4" strokeLinecap="round" />
        <text x={x(nh - 1) - 4} y={pad.t + 8} textAnchor="end" className="fill-[var(--ink-2)] text-[10px]">actual</text>
        <line x1={x(nh - 1)} x2={x(nh - 1)} y1={pad.t} y2={H - pad.b} stroke="var(--axis)" strokeDasharray="2 3" />
        <text x={x(pts.length - 1) + 6} y={y(pts[pts.length - 1].qty) + 3} className="fill-[var(--ink)] text-[10px]">forecast</text>
        {hover !== null && (
          <g>
            <line x1={x(hover)} x2={x(hover)} y1={pad.t} y2={H - pad.b} stroke="var(--axis)" />
            <circle cx={x(hover)} cy={y(pts[hover].qty)} r={4} fill={SERIES} stroke="var(--surface)" strokeWidth={2} />
          </g>
        )}
        <line x1={pad.l} x2={W - pad.r} y1={H - pad.b} y2={H - pad.b} stroke="var(--axis)" />
      </svg>
      {hover !== null && (
        <div className="absolute right-2 top-0 rounded-lg border border-[var(--hairline)] bg-[var(--surface)] px-2.5 py-1.5 text-xs">
          <strong className="tabular-nums">{Math.round(pts[hover].qty).toLocaleString("en-US")} units</strong> · {pts[hover].kind} · week of {pts[hover].week.slice(0, 10)}
        </div>
      )}
    </div>
  );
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

export function compact(v: number) {
  if (v >= 1e6) return `${+(v / 1e6).toFixed(1)}M`;
  if (v >= 1e4) return `${+(v / 1e3).toFixed(0)}K`;
  return v.toLocaleString("en-US", { maximumFractionDigits: 0 });
}

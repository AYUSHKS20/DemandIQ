"use client";

import { useEffect, useRef, useState } from "react";
import { compact, formatDate, full } from "@/lib/overview";
import { niceTicks } from "@/components/TrendChart";

const HEIGHT = 300;
const PAD = { top: 16, right: 16, bottom: 28, left: 52 };

/** `actual` is null on a past day without a record, `expected` when a day cannot be forecast. */
export type ForecastPoint = { date: string; actual?: number | null; expected?: number | null; lower?: number; upper?: number };

/** Past sales, then the forecast line with its shaded 90% range. */
export function ForecastChart({ points, unit }: { points: ForecastPoint[]; unit: "day" | "week" }) {
  const box = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(800);
  const [active, setActive] = useState<number | null>(null);
  useEffect(() => {
    const observer = new ResizeObserver(([entry]) => setWidth(entry.contentRect.width));
    observer.observe(box.current!);
    return () => observer.disconnect();
  }, []);

  const last = points.length - 1;
  const split = points.findIndex((p) => p.expected !== undefined);
  const ticks = niceTicks(Math.max(...points.map((p) => Math.max(p.actual ?? 0, p.upper ?? 0)), 1));
  const top = ticks[ticks.length - 1];
  const plot = Math.max(width - PAD.left - PAD.right, 50);
  const x = (i: number) => PAD.left + (i / last) * plot;
  const y = (v: number) => HEIGHT - PAD.bottom - (v / top) * (HEIGHT - PAD.top - PAD.bottom);
  // The line breaks at unknown days. "h0" makes a single day between two gaps visible as a dot.
  const path = (from: number, to: number, pick: (p: ForecastPoint) => number | null) => {
    let open = false;
    return points.slice(from, to).map((p, i) => {
      const v = pick(p), start = !open;
      open = v !== null;
      return v === null ? "" : `${start ? "M" : "L"}${x(from + i).toFixed(1)},${y(v).toFixed(1)}${start ? "h0" : ""}`;
    }).join("");
  };
  const future = points.slice(split);
  const ranged = future[0]?.lower !== undefined;
  const band = !ranged ? "" : `${path(split, last + 1, (p) => p.upper!)}${future.map((p, i) => `L${x(last - i).toFixed(1)},${y(future[future.length - 1 - i].lower!).toFixed(1)}`).join("")}Z`;
  const labels = Math.min(Math.max(Math.floor(plot / 110), 2), 7);
  const shown = active === null ? null : Math.min(active, last);
  const point = shown === null ? null : points[shown];
  const past = point?.actual !== undefined;
  const value = (past ? point?.actual : point?.expected) ?? null;

  return (
    <>
      <ul className="legend">
        <li><i className="key-actual" />Actual sales</li>
        <li><i className="key-expected" />Expected demand</li>
        {ranged && <li><i className="key-band" />90% range</li>}
      </ul>
      <div className="trend" ref={box}>
        <svg
          width={width} height={HEIGHT} role="img" tabIndex={0}
          aria-label={`Units per ${unit}: sales to ${formatDate(points[split - 1].date)}, then the forecast. Use the arrow keys to read values.`}
          onPointerMove={(e) => {
            const left = e.currentTarget.getBoundingClientRect().left;
            setActive(Math.min(Math.max(Math.round(((e.clientX - left - PAD.left) / plot) * last), 0), last));
          }}
          onPointerLeave={() => setActive(null)}
          onBlur={() => setActive(null)}
          onKeyDown={(e) => {
            const step = e.key === "ArrowLeft" ? -1 : e.key === "ArrowRight" ? 1 : 0;
            if (!step) return;
            e.preventDefault();
            setActive(Math.min(Math.max((shown ?? split) + step, 0), last));
          }}
        >
          {ticks.map((tick) => (
            <g key={tick}>
              <line x1={PAD.left} x2={width - PAD.right} y1={y(tick)} y2={y(tick)} className={tick ? "grid" : "axis"} />
              <text x={PAD.left - 10} y={y(tick) + 4} textAnchor="end">{compact(tick, "units")}</text>
            </g>
          ))}
          {Array.from({ length: labels }, (_, i) => Math.round((i / (labels - 1)) * last)).map((i, n) => (
            <text key={i} x={x(i)} y={HEIGHT - 6} textAnchor={n === 0 ? "start" : n === labels - 1 ? "end" : "middle"}>{formatDate(points[i].date).slice(0, -5)}</text>
          ))}
          {ranged && <path d={band} className="band" />}
          <line x1={x(split - 0.5)} x2={x(split - 0.5)} y1={PAD.top} y2={y(0)} className="now" />
          <path d={path(0, split, (p) => p.actual!)} className="line actual" />
          <path d={path(split, last + 1, (p) => p.expected!)} className="line" />
          {shown !== null && <line x1={x(shown)} x2={x(shown)} y1={PAD.top} y2={y(0)} className="crosshair" />}
          {shown !== null && value !== null && <circle cx={x(shown)} cy={y(value)} r="4.5" className={past ? "dot actual" : "dot"} />}
        </svg>
        {point && (
          <div className="tooltip" role="status" style={{ left: Math.min(Math.max(x(shown!), 90), width - 90) }}>
            <strong>{value === null ? (past ? "No record" : "Not known") : `${full(value, "units")} units ${past ? "sold" : "expected"}`}</strong>
            {point.lower !== undefined && <span>Range {full(point.lower!, "units")} to {full(point.upper!, "units")}</span>}
            <span>{unit === "week" ? "Week of " : ""}{formatDate(point.date)}</span>
          </div>
        )}
      </div>
    </>
  );
}

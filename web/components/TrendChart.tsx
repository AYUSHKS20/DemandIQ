"use client";

import { useEffect, useRef, useState } from "react";
import { compact, formatDate, full, type Metric } from "@/lib/overview";

const HEIGHT = 280;
const PAD = { top: 16, right: 16, bottom: 28, left: 56 };

export function niceTicks(max: number): number[] {
  const rough = max / 4 || 1;
  const power = 10 ** Math.floor(Math.log10(rough));
  const step = [1, 2, 2.5, 5, 10].map((n) => n * power).find((n) => n >= rough)!;
  return Array.from({ length: Math.ceil(max / step) + 1 }, (_, i) => i * step);
}

export function TrendChart({ weeks, values, metric }: { weeks: string[]; values: number[]; metric: Metric }) {
  const box = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(800);
  const [active, setActive] = useState<number | null>(null);

  useEffect(() => {
    const observer = new ResizeObserver(([entry]) => setWidth(entry.contentRect.width));
    observer.observe(box.current!);
    return () => observer.disconnect();
  }, []);

  const last = values.length - 1;
  const ticks = niceTicks(Math.max(...values));
  const top = ticks[ticks.length - 1];
  const plotWidth = Math.max(width - PAD.left - PAD.right, 50);
  const x = (i: number) => PAD.left + (i / last) * plotWidth;
  const y = (v: number) => HEIGHT - PAD.bottom - (v / top) * (HEIGHT - PAD.top - PAD.bottom);
  const line = values.map((v, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(v).toFixed(1)}`).join("");
  const labelCount = Math.min(Math.max(Math.floor(plotWidth / 110), 2), 7);
  const labels = Array.from({ length: labelCount }, (_, i) => Math.round((i / (labelCount - 1)) * last));
  const shown = active === null ? null : Math.min(active, last);

  return (
    <div className="trend" ref={box}>
      <svg
        width={width}
        height={HEIGHT}
        role="img"
        tabIndex={0}
        aria-label={`Weekly ${metric} from ${formatDate(weeks[0])}. Latest week ${full(values[last], metric)}. Use the arrow keys to read each week.`}
        onPointerMove={(event) => {
          const left = event.currentTarget.getBoundingClientRect().left;
          const position = Math.round(((event.clientX - left - PAD.left) / plotWidth) * last);
          setActive(Math.min(Math.max(position, 0), last));
        }}
        onPointerLeave={() => setActive(null)}
        onBlur={() => setActive(null)}
        onKeyDown={(event) => {
          const step = event.key === "ArrowLeft" ? -1 : event.key === "ArrowRight" ? 1 : 0;
          if (!step) return;
          event.preventDefault();
          setActive(Math.min(Math.max((shown ?? last) + step, 0), last));
        }}
      >
        {ticks.map((tick) => (
          <g key={tick}>
            <line x1={PAD.left} x2={width - PAD.right} y1={y(tick)} y2={y(tick)} className={tick ? "grid" : "axis"} />
            <text x={PAD.left - 10} y={y(tick) + 4} textAnchor="end">{compact(tick, metric)}</text>
          </g>
        ))}
        {labels.map((i, position) => (
          <text key={i} x={x(i)} y={HEIGHT - 6} textAnchor={position === 0 ? "start" : position === labelCount - 1 ? "end" : "middle"}>
            {formatDate(weeks[i], false)}
          </text>
        ))}
        <path d={`${line}L${x(last)},${y(0)}L${x(0)},${y(0)}Z`} className="area" />
        <path d={line} className="line" />
        {shown !== null && <line x1={x(shown)} x2={x(shown)} y1={PAD.top} y2={y(0)} className="crosshair" />}
        <circle cx={x(shown ?? last)} cy={y(values[shown ?? last])} r="4.5" className="dot" />
      </svg>
      {shown !== null && (
        <div className="tooltip" role="status" style={{ left: Math.min(Math.max(x(shown), 80), width - 80) }}>
          <strong>{full(values[shown], metric)}</strong>
          <span>Week of {formatDate(weeks[shown])}</span>
        </div>
      )}
    </div>
  );
}

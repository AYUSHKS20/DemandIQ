"use client";

import { useEffect, useState } from "react";
import { Kpi } from "@/components/ui";
import { formatDate, full } from "@/lib/overview";
import { ApiError, type Dataset, type DataReport, downloadUrl, type Finding, readReport, type Season } from "@/lib/workspace";

const count = (value: number) => full(value, "units");
const change = (value = 0) => `${value >= 0 ? "+" : ""}${Math.round(value * 100)}%`;
const MARKS = { pass: ["✓", "Passed"], warn: ["!", "Check"], fail: ["✕", "Failed"] } as const;

function season(name: string, s: Season) {
  const detail = s.highest ? `. Highest in ${s.highest} (${change(s.highest_vs_average)} against average), lowest in ${s.lowest} (${change(s.lowest_vs_average)})` : "";
  const status = s.status === "not applicable" ? "does not apply to this file" : s.status;
  return <li>{name}: {status}{detail}</li>;
}

function Findings({ title, items, link }: { title: string; items: Finding[]; link: string }) {
  return (
    <section className="card spaced">
      <div className="card-head"><h2>{title}</h2>{items.length > 0 && <a className="secondary" href={link}>Download all</a>}</div>
      {items.length ? (
        <div className="table-wrap"><table>
          <thead><tr><th>Reason</th><th className="number">Rows</th><th>For example, file rows</th></tr></thead>
          <tbody>{items.map((item) => <tr key={item.reason}><td className="wrap">{item.reason}</td><td className="number">{count(item.rows)}</td><td>{item.examples.join(", ")}</td></tr>)}</tbody>
        </table></div>
      ) : <p className="muted">None</p>}
    </section>
  );
}

export function DatasetReport({ dataset, version, onVersion, onOffline }: {
  dataset: Dataset; version: number; onVersion: (version: number) => void; onOffline: () => void;
}) {
  const [state, setState] = useState<{ key: string; report?: DataReport; error?: string }>({ key: "" });
  const key = `${dataset.id}/${version}`;
  useEffect(() => {
    let current = true;
    readReport(dataset.id, version).then(
      ({ report }) => { if (current) setState({ key, report }); },
      (error: Error) => {
        if (!current) return;
        if (error instanceof ApiError && error.offline) onOffline();
        else setState({ key, error: error.message });
      },
    );
    return () => { current = false; };
  }, [dataset.id, version, key, onOffline]);

  const loaded = state.key === key && Boolean(state.report);
  useEffect(() => { if (loaded) document.getElementById("report")?.scrollIntoView({ block: "start" }); }, [loaded, dataset.id]);

  // Never show one version's report under another version's name.
  const report = state.key === key ? state.report : undefined;
  const link = (table: string) => downloadUrl(dataset.id, version, table);
  return (
    <div id="report">
      <div className="section-head">
        <h2>{dataset.name}</h2>
        <div className="filters inline">
          <label>Version
            <select value={version} onChange={(e) => onVersion(Number(e.target.value))}>
              {[...dataset.versions].reverse().map((v) => <option key={v.number} value={v.number}>{v.number}: {v.file}, saved {formatDate(v.created_at.slice(0, 10))}</option>)}
            </select>
          </label>
        </div>
      </div>
      {state.key === key && state.error && <p className="card error" role="alert">{state.error}</p>}
      {!report && !(state.key === key && state.error) && <p className="card muted" role="status">Loading the report…</p>}
      {report && (
        <>
          <section className="kpis" aria-label="Dataset summary">
            <Kpi label="Usable rows" value={count(report.rows.usable)} note={`Of ${count(report.rows.read)} in ${report.source.file}`} />
            <Kpi label="Products" value={count(report.products)} note={`In ${count(report.stores)} ${report.stores === 1 ? "store" : "stores"}`} />
            <Kpi label="Sales until" value={formatDate(report.to)} note={`From ${formatDate(report.from)}`} />
            <Kpi label="Quality score" value={`${report.quality.score} of 100`} note="Average of three shares: usable rows, recorded periods, and rows without a correction or outlier" />
          </section>
          <section className="card spaced">
            <h2>{report.readiness.ready ? "Ready for forecasting" : "Not ready for forecasting"}</h2>
            <ul className="checks">
              {report.readiness.checks.map((c) => (
                <li key={c.name}><b className={c.status}><span aria-hidden="true">{MARKS[c.status][0]}</span> {MARKS[c.status][1]}</b><span><strong>{c.name}.</strong> {c.detail}</span></li>
              ))}
            </ul>
            <p><a href={link("series")}>Download the result for each product</a></p>
            <h3>Seasonal patterns</h3>
            <ul>{season("Within the week", report.seasonality.weekly)}{season("Within the year", report.seasonality.yearly)}</ul>
          </section>
          <Findings title="Rows set aside" items={report.problems} link={link("set_aside")} />
          <Findings title="Values corrected" items={report.changes} link={link("changes")} />
          <div className="grid two">
            <section className="card">
              <h2>Please check</h2>
              {report.warnings.length ? <ul className="notes">{report.warnings.map((w) => <li key={w.message}>{w.message}{w.rows ? ` (${count(w.rows)} rows)` : ""}{w.examples.length ? `. For example ${w.examples.join(", ")}` : ""}</li>)}</ul> : <p className="muted">Nothing</p>}
            </section>
            <section className="card">
              <h2>What was done</h2>
              {report.steps.length ? <ul className="notes">{report.steps.map((step) => <li key={step}>{step}</li>)}</ul> : <p className="muted">Nothing beyond reading the file</p>}
              <p><a href={link("gaps")}>Download periods without a record</a></p>
            </section>
          </div>
        </>
      )}
    </div>
  );
}

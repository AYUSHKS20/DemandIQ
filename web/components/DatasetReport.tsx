"use client";

import { useEffect, useState } from "react";
import { StartingForecast } from "@/components/StartingForecast";
import { Kpi } from "@/components/ui";
import { formatDate, full } from "@/lib/overview";
import { type Backend, type Dataset, type DataReport, type Finding, type Season, type Starting, type Table, WorkspaceError } from "@/lib/workspace";

const count = (value: number) => full(value, "units");
const change = (value = 0) => `${value >= 0 ? "+" : ""}${Math.round(value * 100)}%`;
const MARKS = { pass: ["✓", "Passed"], warn: ["!", "Check"], fail: ["✕", "Failed"] } as const;

function season(name: string, s: Season) {
  const detail = s.highest ? `. Highest in ${s.highest} (${change(s.highest_vs_average)} against average), lowest in ${s.lowest} (${change(s.lowest_vs_average)})` : "";
  const status = s.status === "not applicable" ? "does not apply to this file" : s.status;
  return <li>{name}: {status}{detail}</li>;
}

function Findings({ title, items, onDownload }: { title: string; items: Finding[]; onDownload: () => void }) {
  return (
    <section className="card spaced">
      <div className="card-head"><h2>{title}</h2>{items.length > 0 && <button className="secondary" onClick={onDownload}>Download all</button>}</div>
      {items.length ? (
        <div className="table-wrap"><table>
          <thead><tr><th>Reason</th><th className="number">Rows</th><th>For example, file rows</th></tr></thead>
          <tbody>{items.map((item) => <tr key={item.reason}><td className="wrap">{item.reason}</td><td className="number">{count(item.rows)}</td><td>{item.examples.join(", ")}</td></tr>)}</tbody>
        </table></div>
      ) : <p className="muted">None</p>}
    </section>
  );
}

export function DatasetReport({ backend, dataset, version, onVersion, onOffline, onRemoved }: {
  backend: Backend; dataset: Dataset; version: number; onVersion: (version: number) => void; onOffline: () => void; onRemoved: () => void;
}) {
  const [state, setState] = useState<{ key: string; report?: DataReport; starting?: Starting | null; error?: string }>({ key: "" });
  const [removing, setRemoving] = useState(false);
  const [failure, setFailure] = useState("");
  const key = `${dataset.id}/${version}`;
  useEffect(() => {
    let current = true;
    setRemoving(false); setFailure("");
    backend.report(dataset.id, version).then(
      (result) => { if (current) setState({ key, ...result }); },
      (error: Error) => {
        if (!current) return;
        if (error instanceof WorkspaceError && error.offline) onOffline();
        else setState({ key, error: error.message });
      },
    );
    return () => { current = false; };
  }, [backend, dataset.id, version, key, onOffline]);

  const loaded = state.key === key && Boolean(state.report);
  useEffect(() => { if (loaded) document.getElementById("report")?.scrollIntoView({ block: "start" }); }, [loaded, dataset.id]);

  // Never show one version's report under another version's name.
  const report = state.key === key ? state.report : undefined;
  const attempt = (task: Promise<void> | undefined) => { setFailure(""); task?.catch((error: Error) => setFailure(error.message)); };
  const download = (table: Table) => () => attempt(backend.download(dataset.id, version, table));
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
          {backend.remove && (removing ? (
            <>
              <button className="secondary danger" onClick={() => attempt(backend.remove?.(dataset.id).then(onRemoved))}>Delete {dataset.versions.length === 1 ? "it" : `all ${dataset.versions.length} versions`} for good</button>
              <button className="secondary" onClick={() => setRemoving(false)}>Keep it</button>
            </>
          ) : <button className="secondary" onClick={() => setRemoving(true)}>Delete dataset</button>)}
        </div>
      </div>
      {failure && <p className="card error" role="alert">{failure}</p>}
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
            <p><button className="link" onClick={download("series")}>Download the result for each product</button></p>
            <h3>Seasonal patterns</h3>
            <ul>{season("Within the week", report.seasonality.weekly)}{season("Within the year", report.seasonality.yearly)}</ul>
          </section>
          {state.starting && <StartingForecast {...state.starting} />}
          <Findings title="Rows set aside" items={report.problems} onDownload={download("set_aside")} />
          <Findings title="Values corrected" items={report.changes} onDownload={download("changes")} />
          <div className="grid two">
            <section className="card">
              <h2>Please check</h2>
              {report.warnings.length ? <ul className="notes">{report.warnings.map((w) => <li key={w.message}>{w.message}{w.rows ? ` (${count(w.rows)} rows)` : ""}{w.examples.length ? `. For example ${w.examples.join(", ")}` : ""}</li>)}</ul> : <p className="muted">Nothing</p>}
            </section>
            <section className="card">
              <h2>What was done</h2>
              {report.steps.length ? <ul className="notes">{report.steps.map((step) => <li key={step}>{step}</li>)}</ul> : <p className="muted">Nothing beyond reading the file</p>}
              <p><button className="link" onClick={download("gaps")}>Download periods without a record</button></p>
              {backend.kind === "browser" && <p><button className="link" onClick={download("sales")}>Download the cleaned sales</button></p>}
            </section>
          </div>
        </>
      )}
    </div>
  );
}

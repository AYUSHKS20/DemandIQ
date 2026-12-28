"use client";

import { useCallback, useEffect, useState } from "react";
import { AddFile } from "@/components/AddFile";
import { DatasetReport } from "@/components/DatasetReport";
import { PageHead } from "@/components/ui";
import { Upload } from "@/components/Upload";
import { formatDate, full } from "@/lib/overview";
import { API_URL, ApiError, type Dataset, listDatasets } from "@/lib/workspace";

const LABELS = { business: "Real business records", demo: "Simulated", public: "Public research data" };

export function Workspace() {
  const [datasets, setDatasets] = useState<Dataset[] | null>(null);
  const [offline, setOffline] = useState(false);
  const [error, setError] = useState("");
  const [shown, setShown] = useState<{ id: number; version: number } | null>(null);
  const [message, setMessage] = useState("");

  const goOffline = useCallback(() => setOffline(true), []);
  const load = useCallback(async () => {
    setError("");
    try {
      setDatasets(await listDatasets());
      setOffline(false);
    } catch (problem) {
      if (problem instanceof ApiError && problem.offline) setOffline(true);
      else setError((problem as Error).message);
    }
  }, []);
  useEffect(() => { if (API_URL) void load(); }, [load]);

  if (!API_URL) return <Upload />;
  if (offline) return (
    <Upload notice={
      <div className="notice" role="status">
        <strong>The DemandIQ API is not running on this computer.</strong> Saved datasets need it. Start it from the project folder with <code>.\.venv\Scripts\python.exe -m uvicorn api.main:app</code>, then <button className="link" onClick={() => void load()}>try again</button>. Until then you can check a CSV file here without saving it.
      </div>
    } />
  );

  const show = (id: number, version: number) => {
    setShown({ id, version });
  };
  const selected = datasets?.find((d) => d.id === shown?.id);
  return (
    <>
      <PageHead title="Data workspace">Add sales files, check them and keep every version, on this computer only</PageHead>
      {error && <p className="card error spaced-top" role="alert">{error}. <button className="link" onClick={() => void load()}>Try again</button></p>}
      <section className="card spaced-top">
        <h2>Saved datasets</h2>
        {!datasets ? <p className="muted" role="status">{error ? "Not available" : "Loading…"}</p> : !datasets.length ? <p className="muted">None yet. Add a sales file below.</p> : (
          <div className="table-wrap"><table>
            <thead><tr><th>Dataset</th><th>Source</th><th>Forecasting</th><th className="number">Versions</th><th className="number">Rows</th><th className="number">Products</th><th>Sales</th><th className="number">Quality</th></tr></thead>
            <tbody>{datasets.map((d) => {
              const latest = d.versions[d.versions.length - 1];
              return (
                <tr key={d.id} className={d.id === shown?.id ? "selected" : ""}>
                  <td><button className="link" onClick={() => { setMessage(""); show(d.id, latest.number); }}>{d.name}</button></td>
                  <td>{LABELS[d.source]}</td>
                  <td>{latest.ready ? "Ready" : "Not ready"}</td>
                  <td className="number">{d.versions.length}</td>
                  <td className="number">{full(latest.rows, "units")}</td>
                  <td className="number">{full(latest.products, "units")}</td>
                  <td>{formatDate(latest.first_date)} to {formatDate(latest.last_date)}</td>
                  <td className="number">{latest.quality}</td>
                </tr>
              );
            })}</tbody>
          </table></div>
        )}
      </section>
      {datasets && (
        <AddFile datasets={datasets} onOffline={goOffline} onSaved={(dataset, version, created) => {
          setDatasets([...datasets.filter((d) => d.id !== dataset.id), dataset].sort((a, b) => a.name.localeCompare(b.name)));
          setMessage(created ? `Saved as '${dataset.name}', version ${version}.` : `Nothing new: this file is already saved as '${dataset.name}', version ${version}.`);
          show(dataset.id, version);
        }} />
      )}
      {message && <p className="card spaced" role="status">{message}</p>}
      {selected && shown && <DatasetReport dataset={selected} version={shown.version} onVersion={(version) => setShown({ id: selected.id, version })} onOffline={goOffline} />}
    </>
  );
}

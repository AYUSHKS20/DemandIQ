"use client";

import { useCallback, useEffect, useState } from "react";
import { AddFile } from "@/components/AddFile";
import { DatasetReport } from "@/components/DatasetReport";
import { PageHead } from "@/components/ui";
import { formatDate, full } from "@/lib/overview";
import { API_URL, api, browser, type Dataset, WorkspaceError } from "@/lib/workspace";

const LABELS = { business: "Real business records", demo: "Simulated", public: "Public research data" };

export function Workspace() {
  // The API is used only where the site was built or started with its address.
  const [backend, setBackend] = useState(API_URL ? api : browser);
  const [datasets, setDatasets] = useState<Dataset[] | null>(null);
  const [error, setError] = useState("");
  const [shown, setShown] = useState<{ id: number; version: number } | null>(null);
  const [message, setMessage] = useState("");

  const load = useCallback(async (from: typeof backend) => {
    setError("");
    try {
      const found = await from.list();
      setBackend(from); setDatasets(found);
    } catch (problem) {
      if (!(problem instanceof WorkspaceError && problem.offline)) return setError((problem as Error).message);
      setBackend(browser); setShown(null); setMessage("");
      setDatasets(await browser.list().catch((reason: Error) => { setError(reason.message); return null; }));
    }
  }, []);
  useEffect(() => { void load(API_URL ? api : browser); }, [load]);
  const goOffline = useCallback(() => void load(api), [load]);
  const local = backend.kind === "browser";

  const show = (id: number, version: number) => setShown({ id, version });
  const selected = datasets?.find((d) => d.id === shown?.id);
  return (
    <>
      <PageHead title="Data workspace">Add sales files, check them and keep every version, {local ? "in this browser only" : "on this computer only"}</PageHead>
      {local && API_URL && (
        <div className="notice" role="status">
          <strong>The DemandIQ API is not running on this computer.</strong> Files you add now are kept in this browser instead. To use the API, start it from the project folder with <code>.\.venv\Scripts\python.exe -m uvicorn api.main:app</code>, then <button className="link" onClick={() => void load(api)}>try again</button>.
        </div>
      )}
      {local && <p className="note spaced">Your files stay in this browser and are never sent to a server, so other devices cannot see them. Anyone who uses this browser can. Clearing your browsing data deletes them, so keep your original files.</p>}
      {error && <p className="card error spaced-top" role="alert">{error}. <button className="link" onClick={() => void load(backend)}>Try again</button></p>}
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
        <AddFile key={backend.kind} backend={backend} datasets={datasets} onOffline={goOffline} onSaved={(dataset, version, created) => {
          setDatasets([...datasets.filter((d) => d.id !== dataset.id), dataset].sort((a, b) => a.name.toLowerCase().localeCompare(b.name.toLowerCase())));
          setMessage(created ? `Saved as '${dataset.name}', version ${version}.` : `Nothing new: this file is already saved as '${dataset.name}', version ${version}.`);
          show(dataset.id, version);
        }} />
      )}
      {message && <p className="card spaced" role="status">{message}</p>}
      {selected && shown && <DatasetReport backend={backend} dataset={selected} version={shown.version} onVersion={(version) => setShown({ id: selected.id, version })} onOffline={goOffline} onRemoved={() => { setDatasets((datasets ?? []).filter((d) => d.id !== selected.id)); setShown(null); setMessage(`Deleted '${selected.name}' from this browser.`); }} />}
    </>
  );
}

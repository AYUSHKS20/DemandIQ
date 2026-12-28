"use client";

import { useRef, useState } from "react";
import { full } from "@/lib/overview";
import { addDays } from "@/lib/forecast";
import { downloadCsv } from "@/lib/items";
import { type Backend, type Dataset, findByName, mappingProblem, type Options, type Preview, WorkspaceError } from "@/lib/workspace";

const DEFAULTS: Options = { date_order: "auto", repeated_rows: "ask", missing_periods: "keep", outliers: "flag" };
const CHOICES: { key: keyof Options; label: string; options: [string, string][] }[] = [
  { key: "date_order", label: "Dates such as 03/04/2026", options: [["auto", "Work it out, ask me if unclear"], ["dmy", "Day first: 3 April"], ["mdy", "Month first: 4 March"]] },
  { key: "repeated_rows", label: "Several rows for one product on one day", options: [["ask", "Ask me if there are any"], ["combine", "Separate sales: add them up"], ["set_aside", "A mistake: set them aside"]] },
  { key: "missing_periods", label: "Days without a row", options: [["keep", "Unknown: keep as gaps"], ["zero", "Nothing was sold: count as zero"]] },
  { key: "outliers", label: "Unusually high sales", options: [["flag", "Keep and flag"], ["set_aside", "Set aside"]] },
];

/** Made-up sales, so that visitors without a file can try the page. */
const example = () => downloadCsv("demandiq-example.csv", ["date", "product", "store", "units", "price"],
  Array.from({ length: 140 }, (_, i) => [addDays("2026-01-05", i >> 1), `EXAMPLE-${(i % 2) + 1}`, "STORE-1", [12, 10, 11, 13, 18, 25, 21][(i >> 1) % 7] + (i % 3), i % 2 ? 7.25 : 4.5]), []);

export function AddFile({ backend, datasets, onSaved, onOffline }: {
  backend: Backend; datasets: Dataset[]; onSaved: (dataset: Dataset, version: number, created: boolean) => void; onOffline: () => void;
}) {
  const [file, setFile] = useState<File | null>(null);
  const [preview, setPreview] = useState<Preview | null>(null);
  const [columns, setColumns] = useState<Record<string, string>>({});
  const [options, setOptions] = useState(DEFAULTS);
  const [name, setName] = useState("");
  const [source, setSource] = useState("");
  const [busy, setBusy] = useState("");
  const [error, setError] = useState<{ message: string; option: string } | null>(null);
  const latest = useRef(0);

  const fail = (problem: unknown) => {
    if (problem instanceof WorkspaceError && problem.offline) return onOffline();
    setError({ message: (problem as Error).message, option: problem instanceof WorkspaceError ? problem.option : "" });
  };
  const open = async (chosen: File, sheet = "") => {
    // A slow answer for an earlier file must not replace a newer one.
    const request = ++latest.current;
    setBusy("Reading the file…"); setError(null); setPreview(null);
    if (!sheet) {
      setFile(chosen); setOptions(DEFAULTS); setSource("");
      setName(chosen.name.replace(/\.[^.]+$/, "").slice(0, 100));
    }
    try {
      const result = await backend.preview(chosen, sheet);
      if (request !== latest.current) return;
      setPreview(result);
      setColumns(Object.fromEntries(result.fields.map((f) => [f.key, f.column ?? ""])));
    } catch (problem) {
      if (request === latest.current) fail(problem);
    } finally {
      if (request === latest.current) setBusy("");
    }
  };

  const known = findByName(datasets, name);
  const problem = !preview ? "" : mappingProblem(preview.fields, columns)
    || (!name.trim() ? "Give the dataset a name" : !known && !source ? "Choose where the data comes from" : "");
  const save = async () => {
    if (!file || !preview) return;
    setBusy("Checking and saving…"); setError(null);
    try {
      const saved = await backend.save(file, name, known ? "" : source, preview.sheet ?? "", columns, options);
      setFile(null); setPreview(null);
      onSaved(saved.dataset, saved.version, saved.created);
    } catch (reason) {
      fail(reason);
    } finally {
      setBusy("");
    }
  };

  return (
    <section className="card spaced">
      <h2>Add a sales file</h2>
      <p>CSV or Excel, with one row per sale or per day. It needs a date, a product and units sold.</p>
      <div className="filters stack">
        <label>Sales file<input type="file" accept=".csv,.txt,.tsv,.xlsx,.xlsm" disabled={Boolean(busy)} onChange={(e) => { const chosen = e.target.files?.[0]; e.target.value = ""; if (chosen) void open(chosen); }} /></label>
        <button className="secondary" onClick={example}>Download an example</button>
        {preview && preview.sheets.length > 1 && file && (
          <label>Sheet
            <select value={preview.sheet ?? ""} disabled={Boolean(busy)} onChange={(e) => void open(file, e.target.value)}>{preview.sheets.map((sheet) => <option key={sheet}>{sheet}</option>)}</select>
          </label>
        )}
      </div>
      {preview && file && (
        <>
          <h3>{preview.file}: {full(preview.total_rows, "units")} rows</h3>
          {preview.notes.map((note) => <p key={note} className="muted">{note}</p>)}
          <div className="table-wrap"><table>
            <thead><tr><th>Row</th>{preview.columns.map((column) => <th key={column}>{column}</th>)}</tr></thead>
            <tbody>{preview.rows.map((row, i) => <tr key={preview.row_numbers[i]}><td className="muted">{preview.row_numbers[i]}</td>{row.map((cell, n) => <td key={n}>{cell}</td>)}</tr>)}</tbody>
          </table></div>

          <h3>Which column is which?</h3>
          <p className="muted">Matched by name and content. Correct anything that looks wrong.</p>
          <div className="filters form">
            {preview.fields.map((field) => (
              <label key={field.key}>{field.label}{field.required ? " (needed)" : ""}
                <select value={columns[field.key] ?? ""} aria-invalid={field.required && !columns[field.key]} onChange={(e) => setColumns({ ...columns, [field.key]: e.target.value })}>
                  <option value="">Not in the file</option>
                  {preview.columns.map((column) => <option key={column}>{column}</option>)}
                </select>
              </label>
            ))}
          </div>

          <h3>How should it be read?</h3>
          <div className="filters form wide">
            {CHOICES.map(({ key, label, options: values }) => (
              <label key={key}>{label}
                <select value={options[key]} aria-invalid={error?.option === key} onChange={(e) => { setOptions({ ...options, [key]: e.target.value }); setError(null); }}>
                  {values.map(([value, words]) => <option key={value} value={value}>{words}</option>)}
                </select>
              </label>
            ))}
          </div>

          <h3>Save as</h3>
          <div className="filters form">
            <label>Dataset name<input value={name} maxLength={100} list="dataset-names" onChange={(e) => setName(e.target.value)} /></label>
            <datalist id="dataset-names">{datasets.map((d) => <option key={d.id} value={d.name} />)}</datalist>
            <label>Where it comes from
              <select value={known?.source ?? source} disabled={Boolean(known)} aria-invalid={!known && !source} onChange={(e) => setSource(e.target.value)}>
                <option value="">Choose…</option>
                <option value="business">Real business records</option>
                <option value="demo">Simulated, for a demo</option>
                <option value="public">Public research data</option>
              </select>
            </label>
          </div>
          <p className="muted">{known ? `Adds version ${known.versions[known.versions.length - 1].number + 1} to '${known.name}'. Earlier versions stay as they are.` : "Starts a new dataset."}</p>
        </>
      )}
      {error && <p className="error" role="alert">{error.option ? `${error.message.split(". Choose")[0]}. Choose an answer under '${CHOICES.find((c) => c.key === error.option)?.label}', then save again.` : error.message}</p>}
      {preview && (
        <div className="actions">
          <button className="primary" disabled={Boolean(busy || problem)} onClick={() => void save()}>Check and save</button>
          {problem && <span className="muted">{problem}</span>}
        </div>
      )}
      {busy && <p className="muted" role="status">{busy}</p>}
    </section>
  );
}

/**
 * Saved datasets in the visitor's own browser (IndexedDB). Nothing is sent anywhere. As in
 * src/workspace/store.py, every prepared file becomes a new version, and versions never change.
 */
import type { Dataset, DataReport, Options, Preview, Saved, Source, Starting, Table as TableName } from "../workspace.ts";
import { chooseColumns, FIELDS, suggestColumns } from "./columns.ts";
import { type Prepared, prepare, RULES_VERSION } from "./prepare.ts";
import { DataProblem, readTable, type Table } from "./read.ts";
import { isoDay } from "./values.ts";

type StoredDataset = Dataset & { key: string };
type StoredVersion = {
  dataset: number; number: number; report: DataReport; original: Blob;
  tables: Record<TableName, Blob>; starting: Starting | null;
};
const PREVIEW_ROWS = 10;
const DAY = 86_400_000;
const FORECAST_DAYS = 400;
const collapse = (name: string) => name.split(/\s+/).filter(Boolean).join(" ");

const answer = <T>(request: IDBRequest<T>) => new Promise<T>((resolve, reject) => {
  request.onsuccess = () => resolve(request.result);
  request.onerror = () => reject(request.error);
});
const finished = (transaction: IDBTransaction) => new Promise<void>((resolve, reject) => {
  transaction.oncomplete = () => resolve();
  transaction.onerror = transaction.onabort = () => reject(transaction.error);
});

let opened: Promise<IDBDatabase> | null = null;
function database(): Promise<IDBDatabase> {
  opened ??= (async () => {
    const request = indexedDB.open("demandiq", 1);
    request.onupgradeneeded = () => {
      request.result.createObjectStore("datasets", { keyPath: "id", autoIncrement: true }).createIndex("key", "key", { unique: true });
      request.result.createObjectStore("versions", { keyPath: ["dataset", "number"] });
    };
    const db = await answer(request);
    // Another tab may delete or upgrade the database. Holding on to it would block that tab.
    db.onversionchange = () => { db.close(); opened = null; };
    db.onclose = () => { opened = null; };
    return db;
  })().catch(() => {
    opened = null;
    throw new DataProblem("This browser does not allow saving here. Private windows often block it");
  });
  return opened;
}

export async function list(): Promise<Dataset[]> {
  const all: StoredDataset[] = await answer((await database()).transaction("datasets").objectStore("datasets").getAll());
  return all.sort((a, b) => (a.key < b.key ? -1 : 1)).map(publicDataset);
}
const publicDataset = ({ id, name, source, versions }: StoredDataset): Dataset => ({ id, name, source, versions });

const bytes = async (file: File) => new Uint8Array(await file.arrayBuffer());

export async function preview(file: File, sheet: string): Promise<Preview> {
  const table = await readTable(file.name, await bytes(file), sheet);
  const suggested = suggestColumns(table), shown = table.rows.slice(0, PREVIEW_ROWS);
  return {
    file: file.name, sheet: table.sheet, sheets: table.sheets, header_row: table.headerRow, total_rows: table.rows.length,
    columns: table.columns, row_numbers: shown, rows: shown.map((_, i) => table.cells.map((cells) => cells[i])), notes: table.notes,
    fields: Object.entries(FIELDS).map(([key, field]) => ({ key, label: field.label, required: Boolean(field.required), column: suggested[key] ?? null })),
  };
}

export async function save(file: File, name: string, source: string, sheet: string, columns: Record<string, string>, options: Options): Promise<Saved> {
  name = collapse(name);
  if (!name || name.length > 100) throw new DataProblem("A dataset name needs 1 to 100 characters");
  const data = await bytes(file);
  const table = await readTable(file.name, data, sheet);
  const now = new Date();
  const prepared = prepare(table, chooseColumns(table, columns), options, Date.UTC(now.getFullYear(), now.getMonth(), now.getDate()) / DAY);
  const digest = new Uint8Array(await crypto.subtle.digest("SHA-256", data));
  const sha256 = [...digest].map((byte) => byte.toString(16).padStart(2, "0")).join("");
  const tables = writeTables(table, prepared), starting = startingData(prepared);

  // One transaction, so that a version is saved whole or not at all, even with two tabs open.
  const transaction = (await database()).transaction(["datasets", "versions"], "readwrite");
  const done = finished(transaction);
  done.catch(() => {}); // awaited below, or replaced by a clearer error
  try {
    const datasets = transaction.objectStore("datasets"), versions = transaction.objectStore("versions");
    const known: StoredDataset | undefined = await answer(datasets.index("key").get(name.toLowerCase()));
    if (!known && !source) throw new DataProblem(`'${name}' is new. Choose where the data comes from`);
    // Mixing real and simulated records under one name would hide which is which.
    if (known && source && source !== known.source) throw new DataProblem(`'${known.name}' has another source label. Use another name for this data`);
    const report: DataReport = { source: { file: file.name, sheet: table.sheet, sha256, label: known?.source ?? (source as Source) }, ...prepared.report };
    const last = known?.versions.at(-1)?.number ?? 0;
    if (known && last) {
      const latest: StoredVersion = await answer(versions.get([known.id, last]));
      if (sameReading(latest.report, report)) return { dataset: publicDataset(known), version: last, created: false };
    }
    const dataset: Omit<StoredDataset, "id"> & { id?: number } = known ?? { name, key: name.toLowerCase(), source: source as Source, versions: [] };
    dataset.versions = [...dataset.versions, {
      number: last + 1, created_at: now.toISOString(), file: file.name, ready: report.readiness.ready, rows: report.rows.written,
      products: report.products, stores: report.stores, first_date: report.from, last_date: report.to, quality: report.quality.score,
    }];
    const id = Number(await answer(datasets.put(dataset)));
    const version: StoredVersion = { dataset: id, number: last + 1, report, original: new Blob([data]), tables, starting };
    versions.add(version);
    await done;
    return { dataset: publicDataset({ ...dataset, id }), version: last + 1, created: true };
  } catch (error) {
    if (error instanceof DataProblem) throw error;
    if ((error as Error | null)?.name === "QuotaExceededError") throw new DataProblem("This browser has no room left for the file. Delete a dataset or try a shorter period");
    throw new DataProblem("The browser could not save the file. Nothing was changed");
  } finally {
    // Does nothing after a completed save, and undoes everything after a failed one.
    try { transaction.abort(); } catch { /* already finished */ }
  }
}

/** Same file, read in the same way with the same rules. */
function sameReading(a: DataReport, b: DataReport): boolean {
  const sorted = (value: object) => JSON.stringify(Object.entries(value).sort(([x], [y]) => (x < y ? -1 : 1)));
  return a.source.sha256 === b.source.sha256 && a.source.sheet === b.source.sheet && a.rules_version === RULES_VERSION
    && sorted(a.columns) === sorted(b.columns) && sorted(a.options) === sorted(b.options);
}

async function version(dataset: number, number: number): Promise<StoredVersion> {
  const found: StoredVersion | undefined = await answer((await database()).transaction("versions").objectStore("versions").get([dataset, number]));
  if (!found) throw new DataProblem("This dataset is no longer in this browser");
  return found;
}
export async function report(dataset: number, number: number) {
  const { report, starting } = await version(dataset, number);
  return { report, starting };
}
export const table = async (dataset: number, number: number, name: TableName) => (await version(dataset, number)).tables[name];

export async function remove(dataset: number): Promise<void> {
  const transaction = (await database()).transaction(["datasets", "versions"], "readwrite");
  transaction.objectStore("datasets").delete(dataset);
  transaction.objectStore("versions").delete(IDBKeyRange.bound([dataset], [dataset, []]));
  await finished(transaction);
}

type Cell = string | number | boolean | null | undefined;
function csv(header: string[], rows: Cell[][]): Blob {
  const text = (value: Cell) => { const cell = String(value ?? ""); return /[",\r\n]/.test(cell) ? `"${cell.replaceAll('"', '""')}"` : cell; };
  // The byte order mark lets Excel open names with accents or Hindi correctly.
  return new Blob(["\ufeff", [header, ...rows].map((row) => row.map(text).join(",")).join("\r\n"), "\r\n"], { type: "text/csv" });
}

function writeTables(table: Table, { sales, setAside, changes, gaps, series }: Prepared): Record<TableName, Blob> {
  const first = sales[0];
  const fields = [...new Set(["date", "product", "store", "units", "units_source", ...Object.keys(FIELDS), "is_outlier", "source_rows"])].filter((field) => field in first) as (keyof typeof first)[];
  const day = (value: Cell) => (typeof value === "number" ? isoDay(value) : value);
  return {
    sales: csv(fields, sales.map((sale) => fields.map((field) => (FIELDS[field]?.kind === "date" ? day(sale[field]) : sale[field])))),
    set_aside: csv(["row", "reason", ...table.columns], setAside.map((row) => [row.row, row.reason, ...row.cells])),
    changes: csv(["row", "field", "before", "after", "reason"], changes.map((c) => [c.row, c.field, c.before, c.after, c.reason])),
    gaps: csv(["product", "store", "from", "to", "periods"], gaps.map((g) => [g.product, g.store, isoDay(g.from), isoDay(g.to), g.periods])),
    series: csv(["product", "store", "history", "recorded", "units", "status"], series.map((s) => [s.product, s.store, s.history, s.recorded, s.units, s.status])),
  };
}

/** Units per day of all products together, for the starting forecast. A day without rows is null. */
function startingData({ sales, report }: Prepared): Starting | null {
  if (report.frequency !== "daily") return null;
  const last = Date.parse(report.to) / DAY;
  const units: (number | null)[] = Array.from({ length: Math.min(last - Date.parse(report.from) / DAY + 1, FORECAST_DAYS) }, () => null);
  for (const sale of sales) {
    const at = units.length - 1 - (last - sale.date);
    if (at >= 0) units[at] = (units[at] ?? 0) + sale.units;
  }
  return { to: report.to, units };
}

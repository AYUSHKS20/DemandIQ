/**
 * Saved datasets for the data workspace, kept in one of two places with the same rules:
 * by the DemandIQ API on this computer, or inside the visitor's own browser. The public website
 * has no accounts, so there the API address is empty and nothing leaves the browser.
 */
import type { Call, Method, Reply } from "./browser/worker.ts";

export const API_URL = process.env.NEXT_PUBLIC_API_URL ?? (process.env.NODE_ENV === "development" ? "http://127.0.0.1:8000" : "");

export type Source = "business" | "demo" | "public";
export type Version = {
  number: number; created_at: string; file: string; ready: boolean; rows: number; products: number;
  stores: number; first_date: string; last_date: string; quality: number;
};
export type Dataset = { id: number; name: string; source: Source; versions: Version[] };
export type Field = { key: string; label: string; required: boolean; column: string | null };
export type Preview = {
  file: string; sheet: string | null; sheets: string[]; header_row: number; total_rows: number;
  columns: string[]; row_numbers: number[]; rows: string[][]; fields: Field[]; notes: string[];
};
export type Finding = { reason: string; rows: number; examples: number[] };
export type Season = { status: string; strength?: number; highest?: string; highest_vs_average?: number; lowest?: string; lowest_vs_average?: number };
export type Options = { date_order: string; repeated_rows: string; missing_periods: string; outliers: string };
export type DataReport = {
  source: { file: string; sheet: string | null; sha256: string; label: Source }; columns: Record<string, string>;
  rules_version: number; options: Options;
  rows: { read: number; usable: number; set_aside: number; written: number };
  products: number; stores: number; from: string; to: string; frequency: string;
  periods: { expected: number; recorded: number; missing: number };
  problems: Finding[]; changes: Finding[]; steps: string[];
  warnings: { message: string; rows: number | null; examples: string[] }[];
  readiness: { ready: boolean; checks: { name: string; status: "pass" | "warn" | "fail"; detail: string }[] };
  seasonality: { weekly: Season; yearly: Season };
  quality: { score: number; usable_rows: number; periods_recorded: number; rows_without_warnings: number };
};
export type Saved = { dataset: Dataset; version: number; created: boolean };
export type Table = "sales" | "set_aside" | "changes" | "gaps" | "series";
/** Units per day up to `to`. A day without a record is null: unknown, not zero. */
export type Starting = { to: string; units: (number | null)[] };

export interface Backend {
  kind: "api" | "browser";
  list(): Promise<Dataset[]>;
  preview(file: File, sheet: string): Promise<Preview>;
  save(file: File, name: string, source: string, sheet: string, columns: Record<string, string>, options: Options): Promise<Saved>;
  report(id: number, version: number): Promise<{ report: DataReport; starting?: Starting | null }>;
  download(id: number, version: number, table: Table): Promise<void>;
  remove?(id: number): Promise<void>;
}

/** Says what went wrong, and which option to set when the file can be read in two ways. */
export class WorkspaceError extends Error {
  offline: boolean;
  option: string;
  constructor(message: string, offline = false, option = "") {
    super(message);
    this.offline = offline;
    this.option = option;
  }
}

function startDownload(url: string, name = "") {
  const link = document.createElement("a");
  link.href = url;
  link.download = name;
  link.click();
}

// The API on this computer

async function call<T>(path: string, body?: FormData): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${API_URL}/api/v1${path}`, body ? { method: "POST", body } : { cache: "no-store" });
  } catch {
    throw new WorkspaceError("The DemandIQ API on this computer did not answer", true);
  }
  const result = await response.json().catch(() => null);
  if (response.ok && result !== null) return result as T;
  const message = typeof result?.detail === "string" ? result.detail : `The request failed (${response.status})`;
  throw new WorkspaceError(message, false, result?.option ?? "");
}

function form(values: Record<string, string | File>): FormData {
  const body = new FormData();
  for (const [key, value] of Object.entries(values)) if (value) body.set(key, value);
  return body;
}

export const api: Backend = {
  kind: "api",
  list: () => call("/datasets"),
  preview: (file, sheet) => call("/datasets/preview", form({ file, sheet })),
  save: (file, name, source, sheet, columns, options) => call("/datasets/upload", form({ file, name, source, sheet, columns: JSON.stringify(columns), ...options })),
  report: (id, version) => call(`/datasets/${id}/validation?version=${version}`),
  download: async (id, version, table) => startDownload(`${API_URL}/api/v1/datasets/${id}/versions/${version}/${table}.csv`),
};

// This browser

let worker: Worker | null = null;
let calls = 0;
const waiting = new Map<number, { resolve: (value: never) => void; reject: (error: Error) => void }>();

function ask<T>(method: Method, ...args: unknown[]): Promise<T> {
  if (!worker) {
    worker = new Worker(new URL("./browser/worker.ts", import.meta.url), { type: "module" });
    worker.onmessage = ({ data }: MessageEvent<Reply>) => {
      const call = waiting.get(data.id);
      waiting.delete(data.id);
      if (data.error) call?.reject(new WorkspaceError(data.error.message, false, data.error.option));
      else call?.resolve(data.result as never);
    };
    // The worker itself failed, for example because the file filled the memory.
    worker.onerror = () => {
      for (const { reject } of waiting.values()) reject(new WorkspaceError("The browser could not finish this. The file may be too large for it"));
      waiting.clear();
      worker?.terminate();
      worker = null;
    };
  }
  const id = ++calls;
  return new Promise<T>((resolve, reject) => {
    waiting.set(id, { resolve, reject });
    worker!.postMessage({ id, method, args } satisfies Call);
  });
}

export const browser: Backend = {
  kind: "browser",
  list: () => ask("list"),
  preview: (file, sheet) => ask("preview", file, sheet),
  save: async (...args) => {
    const saved = await ask<Saved>("save", ...args);
    // Asks the browser not to clear the data by itself when space runs low.
    void navigator.storage?.persist?.().catch(() => {});
    return saved;
  },
  report: (id, version) => ask("report", id, version),
  download: async (id, version, table) => {
    const url = URL.createObjectURL(await ask<Blob>("table", id, version, table));
    startDownload(url, `${table}-version-${version}.csv`);
    setTimeout(() => URL.revokeObjectURL(url), 60_000);
  },
  remove: (id) => ask("remove", id),
};

/** Names are compared ignoring capital letters and extra spaces. */
const plain = (name: string) => name.trim().replace(/\s+/g, " ").toLowerCase();
export const findByName = (datasets: Dataset[], name: string) => datasets.find((d) => plain(d.name) === plain(name));

/** What still stops a file from being saved, or an empty text. */
export function mappingProblem(fields: Field[], columns: Record<string, string>): string {
  const missing = fields.filter((f) => f.required && !columns[f.key]).map((f) => f.label);
  if (missing.length) return `Choose a column for: ${missing.join(", ")}`;
  const used = Object.values(columns).filter(Boolean);
  const twice = used.find((column, i) => used.indexOf(column) !== i);
  return twice ? `'${twice}' is chosen for two fields` : "";
}

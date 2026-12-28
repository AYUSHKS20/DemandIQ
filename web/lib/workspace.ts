/**
 * Talks to the DemandIQ API on this computer. The public website has no API, because there are
 * no accounts yet, so there the address is empty and the page only checks files in the browser.
 */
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
export type Season = { status: string; highest?: string; highest_vs_average?: number; lowest?: string; lowest_vs_average?: number };
export type DataReport = {
  source: { file: string; sheet: string | null; label: Source }; columns: Record<string, string>;
  rows: { read: number; usable: number; set_aside: number; written: number };
  products: number; stores: number; from: string; to: string; frequency: string;
  problems: Finding[]; changes: Finding[]; steps: string[];
  warnings: { message: string; rows: number | null; examples: string[] }[];
  readiness: { ready: boolean; checks: { name: string; status: "pass" | "warn" | "fail"; detail: string }[] };
  seasonality: { weekly: Season; yearly: Season };
  quality: { score: number; usable_rows: number; periods_recorded: number; rows_without_warnings: number };
};
export type Options = { date_order: string; repeated_rows: string; missing_periods: string; outliers: string };

/** Says what went wrong, and which option to set when the file can be read in two ways. */
export class ApiError extends Error {
  offline: boolean;
  option: string;
  constructor(message: string, offline = false, option = "") {
    super(message);
    this.offline = offline;
    this.option = option;
  }
}

async function call<T>(path: string, body?: FormData): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${API_URL}/api/v1${path}`, body ? { method: "POST", body } : { cache: "no-store" });
  } catch {
    throw new ApiError("The DemandIQ API on this computer did not answer", true);
  }
  const result = await response.json().catch(() => null);
  if (response.ok && result !== null) return result as T;
  const message = typeof result?.detail === "string" ? result.detail : `The request failed (${response.status})`;
  throw new ApiError(message, false, result?.option ?? "");
}

export const listDatasets = () => call<Dataset[]>("/datasets");
export const readReport = (id: number, version: number) => call<{ report: DataReport }>(`/datasets/${id}/validation?version=${version}`);
export const downloadUrl = (id: number, version: number, table: string) => `${API_URL}/api/v1/datasets/${id}/versions/${version}/${table}.csv`;

export function previewFile(file: File, sheet = "") {
  const body = new FormData();
  body.set("file", file);
  if (sheet) body.set("sheet", sheet);
  return call<Preview>("/datasets/preview", body);
}

export function saveFile(file: File, name: string, source: string, sheet: string, columns: Record<string, string>, options: Options) {
  const body = new FormData();
  body.set("file", file);
  body.set("name", name);
  if (source) body.set("source", source);
  if (sheet) body.set("sheet", sheet);
  body.set("columns", JSON.stringify(columns));
  for (const [key, value] of Object.entries(options)) body.set(key, value);
  return call<{ dataset: Dataset; version: number; created: boolean }>("/datasets/upload", body);
}

/** Names are compared as the API does: ignoring capital letters and extra spaces. */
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

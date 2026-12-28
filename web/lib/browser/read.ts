/**
 * Reads a CSV or Excel file in the browser as plain text cells, by the same rules as
 * src/workspace/reader.py. Codes such as 00123 keep their zeros, and every row keeps the number
 * people see in their spreadsheet.
 */
import { toDay, toNumber } from "./values.ts";

/** Something about the file that its owner can fix, or a choice only they can make. */
export class DataProblem extends Error {
  option: string;
  constructor(message: string, option = "") {
    super(message);
    this.option = option;
  }
}

export type Table = {
  columns: string[];
  /** One list of text cells per column. */
  cells: string[][];
  /** The row number in the file, for each row of cells. */
  rows: number[];
  headerRow: number;
  /** Rows with more values than the header has columns. */
  longRows: Set<number>;
  sheet: string | null;
  sheets: string[];
  notes: string[];
};
type Raw = { rows: string[][]; sheet: string | null; sheets: string[]; notes: string[] };

export const MAX_MB = 50;
const MAX_UNPACKED = 400_000_000;
const HEADER_SEARCH_ROWS = 20;
const MAX_CELL = 131_072;

export async function readTable(name: string, data: Uint8Array<ArrayBuffer>, sheet = ""): Promise<Table> {
  if (data.length > MAX_MB * 1e6) throw new DataProblem(`The file is larger than ${MAX_MB} MB. Try a shorter period`);
  const suffix = /\.[^.]*$/.exec(name)?.[0].toLowerCase() ?? "";
  if (suffix === ".xlsx" || suffix === ".xlsm") return readExcel(data, sheet);
  if ([".csv", ".txt", ".tsv"].includes(suffix)) return toTable(readText(data));
  if (suffix === ".xls") throw new DataProblem("Old .xls files are not supported. Save the file as .xlsx");
  throw new DataProblem(`Unsupported file type '${suffix}'. Use .csv or .xlsx`);
}

// CSV

function readText(data: Uint8Array<ArrayBuffer>): Raw {
  const notes: string[] = [];
  let text: string;
  if (data[0] === 0xff && data[1] === 0xfe) text = new TextDecoder("utf-16le").decode(data);
  else if (data[0] === 0xfe && data[1] === 0xff) text = new TextDecoder("utf-16be").decode(data);
  else {
    try {
      text = new TextDecoder("utf-8", { fatal: true }).decode(data);
    } catch {
      text = new TextDecoder("windows-1252").decode(data);
      notes.push("The file is not UTF-8, so it was read as Windows text. Check accented names.");
    }
  }
  if (text.includes("\0")) throw new DataProblem("This does not look like a text file");
  const rows = parseDelimited(text, findDelimiter(text));
  for (const row of rows) for (let i = 0; i < row.length; i++) row[i] = row[i].trim();
  return { rows, sheet: null, sheets: [], notes };
}

/** The separator that splits most of the first rows into the same number of columns. */
function findDelimiter(text: string): string {
  const lines = text.split(/\r\n|\r|\n/, HEADER_SEARCH_ROWS).join("\n");
  let best = ",", bestScore = -1;
  for (const delimiter of [",", ";", "\t", "|"]) {
    const widths = new Map<number, number>();
    for (const row of parseDelimited(lines, delimiter)) widths.set(row.length, (widths.get(row.length) ?? 0) + 1);
    let score = 0;
    for (const [width, n] of widths) if (width > 1) score = Math.max(score, n * width);
    if (score > bestScore) { best = delimiter; bestScore = score; }
  }
  return best;
}

export function parseDelimited(text: string, delimiter: string): string[][] {
  const rows: string[][] = [];
  const end = text.length;
  const separator = delimiter.charCodeAt(0);
  let at = 0;
  while (at < end) {
    const row: string[] = [];
    for (;;) {
      let value = "";
      // A quote only opens a quoted value at its very start. Inches as in 5" stay as they are.
      if (text[at] === '"') {
        at++;
        for (;;) {
          const close = text.indexOf('"', at);
          if (close < 0) { value += text.slice(at); at = end; break; }
          value += text.slice(at, close);
          at = close + 1;
          if (text[at] !== '"') break;
          value += '"';
          at++;
        }
      }
      const start = at;
      while (at < end) {
        const code = text.charCodeAt(at);
        if (code === separator || code === 10 || code === 13) break;
        at++;
      }
      value += text.slice(start, at);
      if (value.length > MAX_CELL) throw new DataProblem("The file could not be read: a value is far too long. A quote mark may be missing");
      row.push(value);
      if (at < end && text.charCodeAt(at) === separator) { at++; continue; }
      break;
    }
    if (at < end) at += text[at] === "\r" && text[at + 1] === "\n" ? 2 : 1;
    rows.push(row);
  }
  return rows;
}

// Excel: a zip archive of XML files

type Entry = { method: number; start: number; size: number };
type Attributes = Record<string, string>;

function listZip(data: Uint8Array<ArrayBuffer>): Map<string, Entry> {
  const view = new DataView(data.buffer, data.byteOffset, data.byteLength);
  let end = data.length - 22;
  while (end >= 0 && view.getUint32(end, true) !== 0x06054b50) end--;
  if (end < 0) throw new Error("not a zip archive");
  const entries = new Map<string, Entry>();
  let at = view.getUint32(end + 16, true);
  for (let left = view.getUint16(end + 10, true); left > 0; left--) {
    if (view.getUint32(at, true) !== 0x02014b50) throw new Error("damaged zip archive");
    const nameLength = view.getUint16(at + 28, true);
    const local = view.getUint32(at + 42, true);
    const start = local + 30 + view.getUint16(local + 26, true) + view.getUint16(local + 28, true);
    const name = new TextDecoder().decode(data.subarray(at + 46, at + 46 + nameLength));
    entries.set(name, { method: view.getUint16(at + 10, true), start, size: view.getUint32(at + 20, true) });
    at += 46 + nameLength + view.getUint16(at + 30, true) + view.getUint16(at + 32, true);
  }
  return entries;
}

/** Text of one file in the archive. A small archive can unpack to fill the memory, so it stops early. */
async function unzip(data: Uint8Array<ArrayBuffer>, entry: Entry, budget: { left: number }): Promise<string> {
  const packed = data.subarray(entry.start, entry.start + entry.size);
  if (entry.method === 0) return new TextDecoder().decode(packed);
  if (entry.method !== 8) throw new Error("unknown compression");
  const reader = new Blob([packed]).stream().pipeThrough(new DecompressionStream("deflate-raw")).getReader();
  const decoder = new TextDecoder(), parts: string[] = [];
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    budget.left -= value.length;
    if (budget.left < 0) {
      await reader.cancel();
      throw new DataProblem("The Excel file is too large. Save the sheet as CSV");
    }
    parts.push(decoder.decode(value, { stream: true }));
  }
  parts.push(decoder.decode());
  return parts.join("");
}

const ENTITIES: Record<string, string> = { amp: "&", lt: "<", gt: ">", quot: '"', apos: "'" };
const unescape = (text: string) => !text.includes("&") ? text : text.replace(/&(#x[\da-f]+|#\d+|\w+);/gi, (whole, code: string) => {
  if (code[0] !== "#") return ENTITIES[code] ?? whole;
  const point = code[1].toLowerCase() === "x" ? parseInt(code.slice(2), 16) : Number(code.slice(1));
  return point <= 0x10ffff ? String.fromCodePoint(point) : whole;
});

/** Walks through XML tags. Prefixes such as x: are left out of names. */
function scanXml(xml: string, open: (name: string, attributes: Attributes) => void, text: (value: string) => void, close: (name: string) => void) {
  const token = /<!--[\s\S]*?-->|<!\[CDATA\[([\s\S]*?)\]\]>|<[?!][^>]*>|<(\/?)([\w.-]+:)?([\w.-]+)((?:[^>"']|"[^"]*"|'[^']*')*)>|([^<]+)/g;
  for (let match = token.exec(xml); match; match = token.exec(xml)) {
    if (match[6] !== undefined) text(unescape(match[6]));
    else if (match[1] !== undefined) text(match[1]);
    else if (match[4] !== undefined) {
      if (match[2]) { close(match[4]); continue; }
      const attributes: Attributes = {};
      for (const [, name, , double, single] of match[5].matchAll(/([\w:.-]+)\s*=\s*("([^"]*)"|'([^']*)')/g)) attributes[name] = unescape(double ?? single);
      open(match[4], attributes);
      if (match[5].endsWith("/")) close(match[4]);
    }
  }
}

const DAY = 86_400_000;
/** Whether a number format shows a date, a time of day or a length of time. */
function isDateFormat(format: string): boolean {
  const plain = format.split(";")[0].replace(/"[^"]*"|\[(?!hh?\]|mm?\]|ss?\])[^\]]*\]/g, "");
  return /(?<![_\\])[dmhysDMHYS]/.test(plain);
}
const isDateFormatId = (id: number) => (id >= 14 && id <= 22) || (id >= 45 && id <= 47);

function excelDate(value: number, epoch1904: boolean): string {
  if (value >= 0 && value < 1) return new Date(Math.round(value * DAY)).toISOString().slice(11, 19);
  // Excel counts a 29 February 1900 that never was.
  const days = !epoch1904 && value > 0 && value < 60 ? value + 1 : value;
  const date = new Date(Date.UTC(epoch1904 ? 1904 : 1899, epoch1904 ? 0 : 11, epoch1904 ? 1 : 30) + Math.round(days * DAY));
  if (Number.isNaN(date.getTime()) || date.getUTCFullYear() > 9999 || date.getUTCFullYear() < 1) return "#VALUE!";
  return dateText(date.toISOString());
}
const dateText = (iso: string) => (iso.slice(11, 19) === "00:00:00" || iso.length <= 10 ? iso.slice(0, 10) : `${iso.slice(0, 10)} ${iso.slice(11, 19)}`);

function numberText(value: string): string {
  // Long codes such as barcodes keep every digit.
  if (/^[+-]?\d+$/.test(value)) return value.replace(/^\+/, "").replace(/^(-?)0+(?=\d)/, "$1");
  const number = Number(value);
  return Number.isFinite(number) ? String(number) : value;
}

/** One sheet. Without a choice, the first that holds a table, as cover pages do not. */
async function readExcel(data: Uint8Array<ArrayBuffer>, wanted: string): Promise<Table> {
  try {
    const files = listZip(data);
    const budget = { left: MAX_UNPACKED };
    const load = async (path: string) => {
      const entry = files.get(path);
      if (!entry) throw new Error(`${path} is missing`);
      return unzip(data, entry, budget);
    };
    /** The files one part of the workbook points at, by ID. */
    const links = async (path: string) => {
      const folder = path.slice(0, path.lastIndexOf("/") + 1);
      const found: { id: string; type: string; path: string }[] = [];
      scanXml(await load(`${folder}_rels/${path.slice(folder.length)}.rels`), (name, a) => {
        if (name !== "Relationship" || a.TargetMode === "External") return;
        const target = new URL(a.Target, `http://x/${folder}`).pathname.slice(1);
        found.push({ id: a.Id, type: a.Type.slice(a.Type.lastIndexOf("/") + 1), path: decodeURIComponent(target) });
      }, () => {}, () => {});
      return found;
    };
    const bookPath = (await links("")).find((link) => link.type === "officeDocument")?.path ?? "xl/workbook.xml";
    const parts = await links(bookPath);
    const sheets: { name: string; path: string }[] = [];
    let epoch1904 = false;
    scanXml(await load(bookPath), (name, a) => {
      if (name === "workbookPr") epoch1904 = ["1", "true"].includes(a.date1904);
      if (name !== "sheet") return;
      const id = Object.entries(a).find(([key]) => key.endsWith(":id"))?.[1];
      const part = parts.find((link) => link.id === id && link.type === "worksheet");
      if (part) sheets.push({ name: a.name, path: part.path });
    }, () => {}, () => {});
    const names = sheets.map((item) => item.name);
    const choices = wanted ? sheets.filter((item) => item.name === wanted) : sheets;
    if (!choices.length) {
      if (!names.length) throw new Error("no sheets");
      throw new DataProblem(`No sheet called '${wanted}'. Sheets: ${names.join(", ")}`);
    }
    const optional = async (type: string) => {
      const path = parts.find((link) => link.type === type)?.path;
      return path && files.has(path) ? load(path) : "";
    };
    const shared = readSharedText(await optional("sharedStrings"));
    const dated = readDateStyles(await optional("styles"));
    let problem: unknown;
    for (const { name, path } of choices) {
      const rows = readSheet(await load(path), shared, dated, epoch1904);
      const others = names.filter((other) => other !== name);
      const notes = !wanted && others.length ? [`Read the sheet '${name}'. Others: ${others.join(", ")}`] : [];
      try {
        return toTable({ rows, sheet: name, sheets: names, notes });
      } catch (error) {
        problem ??= error;
      }
    }
    throw problem;
  } catch (error) {
    if (error instanceof DataProblem) throw error;
    throw new DataProblem("The Excel file could not be opened. It may be damaged or password protected");
  }
}

function readSharedText(xml: string): string[] {
  const shared: string[] = [];
  let value = "", inText = false, reading = false;
  scanXml(xml, (name) => {
    if (name === "si") value = "";
    // rPh holds how Japanese words are pronounced, which is not part of the value.
    if (name === "rPh") reading = true;
    if (name === "t") inText = !reading;
  }, (text) => { if (inText) value += text; }, (name) => {
    if (name === "t") inText = false;
    if (name === "rPh") reading = false;
    if (name === "si") shared.push(value);
  });
  return shared;
}

/** For each cell style, whether it shows numbers as dates. */
function readDateStyles(xml: string): boolean[] {
  const custom = new Map<number, string>(), dated: boolean[] = [];
  let inCells = false;
  scanXml(xml, (name, a) => {
    if (name === "numFmt") custom.set(Number(a.numFmtId), a.formatCode);
    if (name === "cellXfs") inCells = true;
    if (name === "xf" && inCells) {
      const id = Number(a.numFmtId ?? 0), format = custom.get(id);
      dated.push(format === undefined ? isDateFormatId(id) : isDateFormat(format));
    }
  }, () => {}, (name) => { if (name === "cellXfs") inCells = false; });
  return dated;
}

function columnNumber(reference: string): number {
  let column = 0;
  for (const letter of reference) {
    const code = letter.charCodeAt(0);
    if (code < 65 || code > 90) break;
    column = column * 26 + code - 64;
  }
  return column - 1;
}

function readSheet(xml: string, shared: string[], dated: boolean[], epoch1904: boolean): string[][] {
  const rows: string[][] = [];
  let row: string[] = [], column = -1, type = "", style = 0, value = "", inValue = false;
  scanXml(xml, (name, a) => {
    if (name === "row") {
      const number = a.r ? Number(a.r) : rows.length + 1;
      if (!(number > rows.length && number <= 1_048_576)) throw new Error("rows out of order");
      while (rows.length < number - 1) rows.push([]);
      row = []; column = -1;
      rows.push(row);
    } else if (name === "c") {
      column = a.r ? columnNumber(a.r) : column + 1;
      if (!(column >= 0 && column < 16_384)) throw new Error("unknown column");
      type = a.t ?? "n"; style = Number(a.s ?? 0); value = "";
    } else if (name === "v" || name === "t") inValue = true;
  }, (text) => { if (inValue) value += text; }, (name) => {
    if (name === "v" || name === "t") inValue = false;
    if (name !== "c" || value === "") return;
    let text = value;
    if (type === "s") text = shared[Number(value)] ?? "";
    else if (type === "b") text = value === "1" ? "True" : "False";
    else if (type === "d") text = dateText(value);
    else if (type === "n") text = dated[style] ? excelDate(Number(value), epoch1904) : numberText(value);
    while (row.length < column) row.push("");
    row[column] = text.trim();
  });
  return rows;
}

// Rows to a table

/** The first mostly filled row that holds only words. Exports often start with a title. */
function findHeader(rows: string[][]): number {
  const early = rows.slice(0, HEADER_SEARCH_ROWS).map((row) => row.filter(Boolean));
  const widths = early.map((cells) => cells.length).filter(Boolean).sort((a, b) => a - b);
  if (!widths.length) throw new DataProblem("The file is empty");
  const usual = widths[Math.floor((widths.length - 1) / 2)];
  const isWord = (cell: string) => Number.isNaN(toNumber(cell)) && Number.isNaN(toDay(cell, "dmy"));
  const found = early.findIndex((cells) => cells.length > Math.max(usual / 2, 1) && cells.every(isWord));
  if (found >= 0) return found;
  throw new DataProblem("No row with column names was found. Use one row of names, such as date, product, store and units, with one row per sale below it");
}

function toTable({ rows, sheet, sheets, notes }: Raw): Table {
  const headerAt = findHeader(rows);
  const header = [...rows[headerAt]];
  while (header.length && !header[header.length - 1]) header.pop();
  const used = new Map<string, number>();
  const columns = header.map((cell, i) => {
    const name = cell.split(/\s+/).filter(Boolean).join(" ") || `Column ${i + 1}`;
    const times = (used.get(name) ?? 0) + 1;
    used.set(name, times);
    return times === 1 ? name : `${name} (${times})`;
  });
  const cells: string[][] = columns.map(() => []);
  const numbers: number[] = [], longRows = new Set<number>();
  for (let i = headerAt + 1; i < rows.length; i++) {
    const row = rows[i];
    if (!row.some(Boolean)) continue;
    for (let n = columns.length; n < row.length; n++) if (row[n]) longRows.add(i + 1);
    for (let n = 0; n < columns.length; n++) cells[n].push(row[n] ?? "");
    numbers.push(i + 1);
  }
  if (!numbers.length) throw new DataProblem("The file has column names but no data rows");
  return {
    columns, cells, rows: numbers, headerRow: headerAt + 1, longRows, sheet, sheets,
    notes: headerAt ? [...notes, `Skipped ${headerAt} rows above the column names`] : notes,
  };
}

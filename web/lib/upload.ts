/** Checks an uploaded sales file in the browser. Nothing is sent to a server. */

export const REQUIRED = ["date", "product", "store", "units"];

export function parseCsv(text: string): string[][] {
  const rows: string[][] = [];
  let row: string[] = [], cell = "", quoted = false;
  for (let i = 0; i < text.length; i++) {
    const c = text[i];
    if (quoted) {
      if (c !== '"') cell += c;
      else if (text[i + 1] === '"') { cell += '"'; i++; }
      else quoted = false;
    } else if (c === '"') quoted = true;
    else if (c === ",") { row.push(cell); cell = ""; }
    else if (c === "\n" || c === "\r") {
      if (c === "\r" && text[i + 1] === "\n") i++;
      row.push(cell); cell = "";
      if (row.some((value) => value.trim())) rows.push(row);
      row = [];
    } else cell += c;
  }
  row.push(cell);
  if (row.some((value) => value.trim())) rows.push(row);
  return rows;
}

export type Problem = { message: string; rows: number; example: string };
export type Report = {
  rows: number; valid: number; products: number; stores: number; from: string; to: string;
  problems: Problem[]; duplicates: number; missingDays: number;
  /** One entry per day. A day without rows is null: unknown, not zero. */
  daily: { date: string; units: number | null }[];
};
const DAY = 86_400_000;
const iso = (time: number) => new Date(time).toISOString().slice(0, 10);

function readDate(value: string): number | null {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(value)) return null;
  const time = Date.parse(`${value}T00:00:00Z`);
  return Number.isFinite(time) && iso(time) === value ? time : null;
}

export function checkSales(text: string): Report {
  const [head, ...rows] = parseCsv(text.replace(/^\uFEFF/, ""));
  if (!head || !rows.length) throw new Error("The file has no data rows.");
  const names = head.map((name) => name.trim().toLowerCase());
  const missing = REQUIRED.filter((name) => !names.includes(name));
  if (missing.length) throw new Error(`Missing columns: ${missing.join(", ")}. Found: ${names.join(", ")}.`);
  const at = Object.fromEntries(REQUIRED.map((name) => [name, names.indexOf(name)]));
  const priceAt = names.indexOf("price");

  const problems = new Map<string, Problem>();
  const flag = (message: string, line: number, value: string) => {
    const found = problems.get(message);
    if (found) found.rows++;
    else problems.set(message, { message, rows: 1, example: `Row ${line}: ${value || "empty"}` });
  };
  const seen = new Map<string, string>();
  const products = new Set<string>(), stores = new Set<string>(), daily = new Map<number, number>();
  let duplicates = 0, valid = 0;
  rows.forEach((row, i) => {
    const line = i + 2;
    const get = (index: number) => (row[index] ?? "").trim();
    const [date, product, store, units] = REQUIRED.map((name) => get(at[name]));
    const time = readDate(date);
    if (time === null) return flag("Date is not a real date written as YYYY-MM-DD", line, date);
    if (!product || !store) return flag("Product or store is empty", line, `${product}/${store}`);
    if (units === "" || !Number.isFinite(Number(units))) return flag("Units is empty or not a number", line, units);
    if (Number(units) < 0) return flag("Units is negative; record returns separately", line, units);
    const price = priceAt >= 0 ? get(priceAt) : "";
    if (price && !(Number(price) > 0)) return flag("Price is not above zero", line, price);
    const key = JSON.stringify([date, product, store]), value = `${Number(units)}|${price}`;
    if (seen.has(key)) {
      if (seen.get(key) === value) duplicates++;
      else flag("Same date, product and store with different values", line, `${date} ${product} ${store}`);
      return;
    }
    seen.set(key, value);
    valid++;
    products.add(product); stores.add(store);
    daily.set(time, (daily.get(time) ?? 0) + Number(units));
  });
  if (!valid) throw new Error(`No usable rows. First problem: ${[...problems.values()][0].message}.`);
  let first = Infinity, last = -Infinity;
  for (const time of daily.keys()) { first = Math.min(first, time); last = Math.max(last, time); }
  const length = (last - first) / DAY + 1;
  if (length > 7500) throw new Error("Dates span more than 20 years. Check the date column.");
  const series = Array.from({ length }, (_, i) => ({ date: iso(first + i * DAY), units: daily.get(first + i * DAY) ?? null }));
  return {
    rows: rows.length, valid, products: products.size, stores: stores.size, from: iso(first), to: iso(last),
    problems: [...problems.values()], duplicates, missingDays: length - daily.size, daily: series,
  };
}

/**
 * Average of the last four recorded sales on the same weekday: a simple starting point, not the
 * trained model. Days without a record are skipped. A weekday that was never recorded stays null.
 */
export function weekdayForecast(units: (number | null)[], days: number): (number | null)[] {
  const byWeekday = Array.from({ length: 7 }, (_, i) => {
    const recent: number[] = [];
    for (let day = units.length - 7 + i; day >= 0 && recent.length < 4; day -= 7) {
      const value = units[day];
      if (value !== null && value !== undefined) recent.push(value);
    }
    return recent.length ? recent.reduce((a, b) => a + b, 0) / recent.length : null;
  });
  return Array.from({ length: days }, (_, i) => byWeekday[i % 7]);
}

/** Error on the recorded days of the last 28, when forecast from the days before them. */
export function weekdayTest(units: (number | null)[]): number | null {
  if (units.length < 56) return null;
  const guess = weekdayForecast(units.slice(0, -28), 28);
  let error = 0, total = 0, days = 0;
  units.slice(-28).forEach((actual, i) => {
    const expected = guess[i];
    if (actual === null || expected === null) return;
    error += Math.abs(actual - expected); total += actual; days++;
  });
  return days >= 14 && total > 0 ? error / total : null;
}

/**
 * Checks and cleans a sales file in the browser, by the same rules as src/workspace/prepare.py.
 * Tests run both on the same files and compare the results, so change them together.
 */
import type { DataReport, Finding, Options } from "../workspace.ts";
import { FIELDS } from "./columns.ts";
import { DataProblem, type Table } from "./read.ts";
import { assess, assessSeries, findSeasons, groupBy, median, round, type SeriesResult } from "./readiness.ts";
import { dateStyles, findDateOrder, isBlank, isoDay, type Order, readAll, toDay, toFlag, toNumber } from "./values.ts";

// The same number as in src/workspace/prepare.py. Raise both when a rule changes.
export const RULES_VERSION = 2;
const EXACT_COPY = "Exact copy of an earlier row";
const EARLIEST = Date.UTC(1990, 0, 1) / 86_400_000;
const SINGLE_STORE = "MAIN";
const MAX_ROWS = 2_000_000;
const MIN_SALES_FOR_OUTLIERS = 20;
const EXAMPLES = 3;

export type Frequency = "daily" | "weekly" | "month_start" | "month_end";
/** One cleaned record. Dates are days since 1970, and null is an unknown value. */
export type Sale = {
  date: number; product: string; store: string; units: number; units_source: string; is_outlier: boolean; source_rows?: number;
  price?: number | null; promotion?: boolean | null; on_hand?: number | null; stockout?: boolean | null;
  supplier?: string | null; order_date?: number | null; delivery_date?: number | null;
};
type Optional = "price" | "promotion" | "on_hand" | "stockout" | "supplier" | "order_date" | "delivery_date";
export type Change = { row: number; field: string; before: string; after: string; reason: string };
export type Gap = { product: string; store: string; from: number; to: number; periods: number };
export type Prepared = {
  sales: Sale[]; setAside: { row: number; reason: string; cells: string[] }[]; changes: Change[]; gaps: Gap[];
  series: SeriesResult[]; report: Omit<DataReport, "source">;
};

const count = (value: number) => value.toLocaleString("en-US");
const compare = (a: string, b: string) => (a < b ? -1 : a > b ? 1 : 0);
const tidy = (cell: string) => cell.replace(/\s+/g, " ").trim();
/** One text for several values, which no value can imitate. */
const key = (...values: (string | number)[]) => values.join("\u0000");

export function prepare(table: Table, mapping: Record<string, string>, options: Options, today: number): Prepared {
  const { rows } = table, n = rows.length;
  const cellsOf = (field: string) => table.cells[table.columns.indexOf(mapping[field])];
  const reasons: (string | null)[] = rows.map((row) => (table.longRows.has(row) ? "More values than columns. A comma inside a value may need quotes" : null));
  const changes: Change[] = [], steps = [...table.notes], warnings: DataReport["warnings"] = [];
  const setAside = (bad: (i: number) => boolean, reason: string) => { for (let i = 0; i < n; i++) if (reasons[i] === null && bad(i)) reasons[i] = reason; };
  const warn = (message: string, at?: number[], examples: string[] = []) => {
    if (at && !at.length) return;
    warnings.push({ message, rows: at ? at.length : null, examples: at ? at.slice(0, EXAMPLES).map((i) => `row ${rows[i]}`) : examples });
  };
  const usable = () => reasons.flatMap((reason, i) => (reason === null ? [i] : []));
  /** Empties a value that cannot be right but does not make the sale itself unusable. */
  const blank = (field: string, values: unknown[], bad: (i: number) => boolean, reason: string) => {
    const cells = cellsOf(field);
    for (let i = 0; i < n; i++) if (reasons[i] === null && bad(i)) {
      changes.push({ row: rows[i], field, before: cells[i], after: "", reason });
      values[i] = null;
    }
  };

  // Dates
  const dateFields = Object.keys(FIELDS).filter((field) => FIELDS[field].kind === "date" && mapping[field]);
  let order: Order = options.date_order === "auto" ? null : (options.date_order as Order);
  if (!order) {
    const found = findDateOrder(dateFields.flatMap(cellsOf));
    if ("unclear" in found) throw new DataProblem(found.unclear, "date_order");
    order = found.order;
  }
  if (order) steps.push(`Read dates such as 03/04/2026 as ${order === "dmy" ? "day first" : "month first"}`);
  const extra: { [field in Optional]?: unknown[] } = {};
  let dates: number[] = [];
  for (const field of dateFields) {
    const cells = cellsOf(field), days = readAll(cells, (cell) => toDay(cell, order));
    if (field === "date") dates = days;
    else {
      const values: (number | null)[] = days.map((day) => (Number.isNaN(day) ? null : day));
      blank(field, values, (i) => values[i] === null && !isBlank(cells[i]), "Not a real date, so left empty");
      extra[field as Optional] = values;
    }
    if (dateStyles(cells) > 1) warn(`'${mapping[field]}' mixes several ways of writing dates. Excel can swap day and month when it converts only some of them, so check a few rows`);
  }
  const dateCells = cellsOf("date");
  setAside((i) => isBlank(dateCells[i]), "Date is empty");
  setAside((i) => Number.isNaN(dates[i]), "Date is not a real date");
  setAside((i) => dates[i] > today, "Date is in the future");
  setAside((i) => dates[i] < EARLIEST, "Date is before 1990");

  // IDs: tidy spaces and join spellings that differ only in capital letters
  const readIds = (field: "product" | "store"): (string | null)[] => {
    if (!mapping[field]) {
      steps.push(`The file has no store column, so all sales belong to '${SINGLE_STORE}'`);
      return rows.map(() => SINGLE_STORE);
    }
    const cells = cellsOf(field), empty = readAll(cells, isBlank), clean = readAll(cells, tidy);
    setAside((i) => empty[i], `${FIELDS[field].label} is empty`);
    const spellings = new Map<string, number>();
    clean.forEach((id, i) => { if (!empty[i]) spellings.set(id, (spellings.get(id) ?? 0) + 1); });
    const preferred = new Map<string, string>();
    for (const [id] of [...spellings].sort((a, b) => b[1] - a[1])) if (!preferred.has(id.toLowerCase())) preferred.set(id.toLowerCase(), id);
    const ids = readAll(clean, (id) => preferred.get(id.toLowerCase()) ?? id);
    ids.forEach((id, i) => { if (!empty[i] && id !== cells[i]) changes.push({ row: rows[i], field, before: cells[i], after: id, reason: "Same ID written in different ways" }); });
    const bare = groupBy([...preferred.values()], (id) => id.toLowerCase().replace(/[^\p{L}\p{N}]+/gu, ""));
    const alike = [...bare].filter(([name, group]) => name && group.length > 1).flatMap(([, group]) => group);
    if (alike.length) warn(`${alike.length} ${field} IDs differ from another only in punctuation. They were kept apart`, undefined, alike.sort(compare).slice(0, EXAMPLES));
    return ids.map((id, i) => (empty[i] ? null : id));
  };
  const products = readIds("product"), stores = readIds("store");

  // Units
  const unitCells = cellsOf("units"), units = readAll(unitCells, toNumber), unitLabel = FIELDS.units.label;
  setAside((i) => isBlank(unitCells[i]), `${unitLabel} is empty, which is not the same as zero`);
  setAside((i) => Number.isNaN(units[i]), `${unitLabel} is not a number`);
  setAside((i) => units[i] < 0, `${unitLabel} is negative. Record returns separately`);
  warn("Units are not whole numbers", usable().filter((i) => units[i] % 1 !== 0));

  // Optional columns
  for (const [field, { kind, label }] of Object.entries(FIELDS)) {
    if (!mapping[field] || ["date", "product", "store", "units"].includes(field) || kind === "date") continue;
    const cells = cellsOf(field);
    let values: unknown[];
    if (kind === "text") values = readAll(cells, (cell) => (isBlank(cell) ? null : cell.replace(/\s+/g, " ")));
    else {
      values = readAll<unknown>(cells, kind === "flag" ? toFlag : (cell) => { const number = toNumber(cell); return Number.isNaN(number) ? null : number; });
      blank(field, values, (i) => values[i] === null && !isBlank(cells[i]), `${label} is not ${kind === "number" ? "a number" : "a yes or no"}, so left empty`);
    }
    extra[field as Optional] = values;
  }
  const { price, on_hand: onHand, order_date: ordered, delivery_date: delivered } = extra as Record<string, (number | null)[] | undefined>;
  if (price) blank("price", price, (i) => price[i] !== null && price[i]! <= 0, "Price is not above zero, so left empty");
  if (onHand) blank("on_hand", onHand, (i) => onHand[i] !== null && onHand[i]! < 0, "Stock is negative, so left empty");
  if (ordered && delivered) blank("delivery_date", delivered, (i) => ordered[i] !== null && delivered[i] !== null && delivered[i]! < ordered[i]!, "Delivered before it was ordered, so left empty");

  const saleKey = (i: number) => key(dates[i], products[i]!, stores[i]!);
  // A row that was set aside is an unknown amount, not a day without sales.
  const recorded = rows.flatMap((_, i) => (!Number.isNaN(dates[i]) && products[i] !== null && stores[i] !== null ? [i] : []));

  // Repeated rows
  const repeated = () => [...groupBy(usable(), saleKey).values()].filter((group) => group.length > 1).flat().sort((a, b) => a - b);
  const again = repeated();
  if (again.length) {
    const seen = new Set<string>();
    const copies = new Set(again.filter((i) => { const whole = key(...table.cells.map((cells) => cells[i])); return seen.size === seen.add(whole).size; }));
    // Two equal rows can be two real sales, so they are added but pointed out.
    if (options.repeated_rows === "combine") warn("Rows identical to an earlier row were added as separate sales", [...copies]);
    else {
      setAside((i) => copies.has(i), EXACT_COPY);
      const clash = new Set(repeated());
      if (clash.size && options.repeated_rows === "ask") {
        throw new DataProblem(`${clash.size} rows share a date, product and store with a different row (for example rows ${[...clash].slice(0, EXAMPLES).map((i) => rows[i]).join(", ")}). Choose repeated rows: 'combine' if each row is a separate sale, or 'set_aside' if there should be only one`, "repeated_rows");
      }
      setAside((i) => clash.has(i), "Several different rows for the same date, product and store");
    }
  }

  // Sales far above a product's own usual level. Days without sales are ignored.
  const unusual = new Set<number>();
  for (const group of groupBy(usable().filter((i) => units[i] > 0), (i) => key(products[i]!, stores[i]!)).values()) {
    if (group.length < MIN_SALES_FOR_OUTLIERS) continue;
    const sorted = group.map((i) => units[i]).sort((a, b) => a - b);
    const quantile = (share: number) => { const at = (sorted.length - 1) * share, low = Math.floor(at); return sorted[low] + (sorted[Math.min(low + 1, sorted.length - 1)] - sorted[low]) * (at - low); };
    const [q1, q2, q3] = [0.25, 0.5, 0.75].map(quantile);
    const limit = Math.max(q3 + 3 * Math.max(q3 - q1, 1), 3 * q2);
    for (const i of group) if (units[i] > limit) unusual.add(i);
  }
  if (options.outliers === "set_aside") {
    setAside((i) => unusual.has(i), "Units far above this product's usual sales");
    unusual.clear();
  } else warn("Units far above this product's usual sales. Kept and flagged", [...unusual].sort((a, b) => a - b));

  const kept = usable();
  if (!kept.length) {
    const most = [...groupBy(reasons, (reason) => reason).entries()].sort((a, b) => b[1].length - a[1].length)[0][0];
    throw new DataProblem(`No usable rows. Most common problem: ${most}`);
  }

  // Values that contradict each other
  const promotion = extra.promotion as (boolean | null)[] | undefined, stockout = extra.stockout as (boolean | null)[] | undefined;
  if (price) {
    const medians = (at: number[]) => new Map([...groupBy(at.filter((i) => price[i] !== null), (i) => products[i])].map(([id, group]) => [id, median(group.map((i) => price[i]!))]));
    const usual = medians(kept), priced = kept.filter((i) => price[i] !== null);
    warn("Price is over 5 times above or below the product's usual", priced.filter((i) => price[i]! > 5 * usual.get(products[i])! || price[i]! < usual.get(products[i])! / 5));
    if (promotion) {
      const normal = medians(kept.filter((i) => !promotion[i]));
      warn("Promotion price is above the product's normal price", priced.filter((i) => promotion[i] && price[i]! > (normal.get(products[i]) ?? Infinity)));
    }
  }
  if (stockout && onHand) warn("Marked out of stock but stock on hand is above zero", kept.filter((i) => stockout[i] && (onHand[i] ?? 0) > 0));

  const changedRows = new Set(changes.map((change) => change.row));
  const clean = kept.filter((i) => !changedRows.has(rows[i]) && !unusual.has(i)).length;

  let sales: Sale[] = kept.map((i) => ({
    date: dates[i], product: products[i]!, store: stores[i]!, units: units[i], units_source: "observed", is_outlier: unusual.has(i),
    ...Object.fromEntries(Object.entries(extra).map(([field, values]) => [field, values![i]])),
  }));
  if (options.repeated_rows === "combine") {
    const before = sales.length;
    sales = combine(sales, extra, (message) => warn(message));
    steps.push(`Added up ${before} rows into ${sales.length} by date, product and store`);
  }

  // Periods
  const frequency = findFrequency(sales);
  const period = (date: number) => toPeriod(date, frequency);
  const offset = (((sales[0].date % 7) + 7) % 7);
  let series = bySeries(sales);
  const { gaps, expected } = findGaps(series, period);
  const missing = gaps.reduce((sum, gap) => sum + gap.periods, 0);
  let from = Infinity, to = -Infinity;
  for (const sale of sales) { from = Math.min(from, sale.date); to = Math.max(to, sale.date); }
  if (to - from + 1 < 364) warn(`Only ${to - from + 1} days of history. A full year is needed to learn the seasons`);
  if (frequency === "daily") {
    const weekly = series.filter((group) => group.length >= 5 && group.every((sale) => (sale.date - group[0].date) % 7 === 0)).length;
    if (weekly) warn(`${weekly} products are recorded on one weekday only. Check whether weekly totals are mixed with daily sales`);
  }
  if (options.missing_periods === "zero" && missing) {
    if (sales.length + missing > MAX_ROWS) throw new DataProblem(`Filling ${count(missing)} gaps would make the dataset too large`);
    const known = new Set(recorded.map((i) => key(products[i]!, stores[i]!, period(dates[i]))));
    const empty = Object.fromEntries(Object.keys(extra).map((field) => [field, null]));
    let added = 0;
    for (const { product, store, start, periods } of gaps) for (let p = start; p < start + periods; p++) {
      if (known.has(key(product, store, p))) continue;
      added++;
      sales.push({
        date: toDate(p, frequency, offset), product, store, units: 0, units_source: "assumed_zero", is_outlier: false, ...empty,
        ...(options.repeated_rows === "combine" ? { source_rows: 0 } : {}),
      });
    }
    const skipped = missing - added;
    steps.push(`Added ${added} rows with zero units, as you said a missing row means no sale${skipped ? `. Left ${skipped} gaps open, because their rows were set aside` : ""}`);
    series = bySeries(sales);
  }

  const results = assessSeries(series, frequency, period);
  const copies = reasons.filter((reason) => reason === EXACT_COPY).length;
  const shares = { usable_rows: kept.length / n, periods_recorded: (expected - missing) / expected, rows_without_warnings: clean / kept.length };
  changes.sort((a, b) => a.row - b.row);
  const aside = reasons.flatMap((reason, i) => (reason === null ? [] : [{ row: rows[i], reason, cells: table.cells.map((cells) => cells[i]) }]));
  return {
    sales: sales.sort((a, b) => compare(a.store, b.store) || compare(a.product, b.product) || a.date - b.date),
    setAside: aside, changes, series: results,
    gaps: gaps.map(({ start, periods, ...gap }) => ({ ...gap, from: toDate(start, frequency, offset), to: toDate(start + periods - 1, frequency, offset), periods })),
    report: {
      rules_version: RULES_VERSION, columns: mapping, options,
      rows: { read: n, usable: kept.length, set_aside: n - kept.length, written: sales.length },
      products: new Set(sales.map((sale) => sale.product)).size, stores: new Set(sales.map((sale) => sale.store)).size,
      from: isoDay(from), to: isoDay(to), frequency, periods: { expected, recorded: expected - missing, missing },
      problems: summary(aside), changes: summary(changes), steps, warnings,
      readiness: assess(results, kept.length, n - copies, frequency),
      seasonality: findSeasons(series, frequency),
      quality: {
        // Rounded down, so 100 always means that nothing at all was found.
        score: Math.floor((100 * (shares.usable_rows + shares.periods_recorded + shares.rows_without_warnings)) / 3 + 1e-9),
        usable_rows: round(shares.usable_rows, 4), periods_recorded: round(shares.periods_recorded, 4), rows_without_warnings: round(shares.rows_without_warnings, 4),
      },
    },
  };
}

function summary(items: { row: number; reason: string }[]): Finding[] {
  return [...groupBy(items, (item) => item.reason)]
    .sort(([a, one], [b, other]) => other.length - one.length || compare(a, b))
    .map(([reason, group]) => ({ reason, rows: group.length, examples: group.slice(0, EXAMPLES).map((item) => item.row) }));
}

/** Adds up rows that are separate sales of one product on one day. */
function combine(sales: Sale[], extra: { [field in Optional]?: unknown[] }, warn: (message: string) => void): Sale[] {
  const groups = [...groupBy(sales, (sale) => key(sale.date, sale.product, sale.store)).values()];
  const result = groups.map((group): Sale => {
    const sale: Sale = {
      ...group[0], units: group.reduce((sum, row) => sum + row.units, 0),
      is_outlier: group.some((row) => row.is_outlier), source_rows: group.length,
    };
    if (extra.price) {
      // Average price paid per unit. Rows without units or price carry no weight.
      const priced = group.filter((row) => typeof row.price === "number");
      const weight = priced.reduce((sum, row) => sum + row.units, 0);
      const paid = priced.reduce((sum, row) => sum + row.price! * row.units, 0);
      sale.price = weight > 0 ? paid / weight : priced.length ? priced.reduce((sum, row) => sum + row.price!, 0) / priced.length : null;
    }
    if (extra.promotion) {
      const flags = group.map((row) => row.promotion).filter((flag) => flag !== null);
      sale.promotion = flags.length ? flags.includes(true) : null;
    }
    return sale;
  });
  for (const field of (["order_date", "delivery_date", "on_hand", "stockout", "supplier"] as const).filter((name) => extra[name])) {
    // A day has one stock level or supplier. When rows disagree, none can be trusted.
    let differing = 0;
    groups.forEach((group, i) => {
      const values = new Set(group.map((row) => row[field]).filter((value) => value !== null));
      if (values.size > 1) differing++;
      Object.assign(result[i], { [field]: values.size === 1 ? [...values][0] : null });
    });
    if (differing) warn(`${field} differed between combined rows and was left empty ${differing} times`);
  }
  return result;
}

const at = (date: number) => new Date(date * 86_400_000);

/** How often sales are recorded, from the dates that occur. */
function findFrequency(sales: Sale[]): Frequency {
  const dates = [...new Set(sales.map((sale) => sale.date))];
  if (dates.length >= 3) {
    if (dates.every((date) => at(date).getUTCDate() === 1)) return "month_start";
    if (dates.every((date) => at(date + 1).getUTCDate() === 1)) return "month_end";
    if (dates.every((date) => (date - dates[0]) % 7 === 0)) return "weekly";
  }
  return "daily";
}

/** Numbers periods so that neighbours differ by one. */
function toPeriod(date: number, frequency: Frequency): number {
  if (frequency === "daily") return date;
  // Every weekly date falls on the same weekday, so whole weeks keep them apart.
  if (frequency === "weekly") return Math.floor(date / 7);
  return at(date).getUTCFullYear() * 12 + at(date).getUTCMonth();
}

function toDate(period: number, frequency: Frequency, offset: number): number {
  if (frequency === "daily") return period;
  if (frequency === "weekly") return period * 7 + offset;
  const month = frequency === "month_start" ? period : period + 1;
  return Date.UTC(Math.floor(month / 12), month % 12, 1) / 86_400_000 - (frequency === "month_start" ? 0 : 1);
}

/** Sales of each product in each store, in order of product, store and date. */
function bySeries(sales: Sale[]): Sale[][] {
  return [...groupBy(sales, (sale) => key(sale.product, sale.store)).values()]
    .sort(([a], [b]) => compare(a.product, b.product) || compare(a.store, b.store))
    .map((group) => group.sort((a, b) => a.date - b.date));
}

/**
 * Runs of periods without a record, and how many periods should exist in total. A series runs
 * from its own first record to the last record of its store, because before its first record
 * the product may not have been on sale yet.
 */
function findGaps(series: Sale[][], period: (date: number) => number) {
  const storeEnd = new Map<string, number>();
  for (const [first, ...rest] of series) {
    const last = rest.length ? rest[rest.length - 1] : first;
    storeEnd.set(first.store, Math.max(storeEnd.get(first.store) ?? -Infinity, period(last.date)));
  }
  const gaps: { product: string; store: string; start: number; periods: number }[] = [];
  let expected = 0;
  for (const group of series) {
    const { product, store } = group[0], end = storeEnd.get(store)!;
    expected += end - period(group[0].date) + 1;
    group.forEach((sale, i) => {
      const here = period(sale.date), next = i + 1 < group.length ? period(group[i + 1].date) : end + 1;
      if (next - here > 1) gaps.push({ product, store, start: here + 1, periods: next - here - 1 });
    });
  }
  return { gaps, expected };
}

/** Decides whether data can be forecast and finds its seasons, as src/workspace/readiness.py does. */
import type { DataReport, Season } from "../workspace.ts";
import type { Frequency, Sale } from "./prepare.ts";

// Copied from configs/workspace.yaml. A test fails when the two differ.
export const RULES = {
  readiness: { fail_below: 0.5, warn_below: 0.95, min_history: { daily: 60, weekly: 26, monthly: 24 } },
  seasonality: { max_p_value: 0.01, possible_p_value: 0.05, min_strength: 0.1, min_weeks: 8, min_months: 36 },
};
export type SeriesResult = { product: string; store: string; history: number; recorded: number; units: number; status: string };
const WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];
const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];

/** Rounds as Python does: an exact half goes to the even digit. */
export function fixed(value: number, digits: number): string {
  const rounded = value.toFixed(digits);
  const [, decimals = ""] = Math.abs(value).toFixed(60).split(".");
  if (!/^50*$/.test(decimals.slice(digits))) return rounded;
  const last = Number(rounded[rounded.length - 1]);
  return last % 2 ? (Number(rounded) - Math.sign(value) * 10 ** -digits).toFixed(digits) : rounded;
}
export const round = (value: number, digits: number) => Number(fixed(value, digits));
const percent = (share: number) => `${fixed(share * 100, 1)}%`;
const count = (value: number) => value.toLocaleString("en-US");
const total = (values: number[]) => values.reduce((sum, value) => sum + value, 0);
const mean = (values: number[]) => total(values) / values.length;
export function groupBy<T, K>(rows: T[], key: (row: T) => K): Map<K, T[]> {
  const groups = new Map<K, T[]>();
  for (const row of rows) {
    const name = key(row), group = groups.get(name);
    if (group) group.push(row);
    else groups.set(name, [row]);
  }
  return groups;
}
export function median(values: number[]): number {
  const sorted = [...values].sort((a, b) => a - b), middle = sorted.length >> 1;
  return sorted.length % 2 ? sorted[middle] : (sorted[middle - 1] + sorted[middle]) / 2;
}
const minHistory = (frequency: Frequency) => RULES.readiness.min_history[frequency === "daily" || frequency === "weekly" ? frequency : "monthly"];

/** Says for each product in each store whether it can be forecast from its own history. */
export function assessSeries(series: Sale[][], frequency: Frequency, period: (date: number) => number): SeriesResult[] {
  const storeEnd = new Map<string, number>();
  for (const rows of series) for (const row of rows) storeEnd.set(row.store, Math.max(storeEnd.get(row.store) ?? -Infinity, period(row.date)));
  return series.map((rows) => {
    let first = Infinity;
    for (const row of rows) first = Math.min(first, period(row.date));
    const { product, store } = rows[0];
    const history = storeEnd.get(store)! - first + 1, recorded = rows.length, units = total(rows.map((row) => row.units));
    const status = units <= 0 ? "Never sold"
      : history < minHistory(frequency) ? "Not enough history"
        : recorded / history < RULES.readiness.fail_below ? "Too many missing periods" : "Ready";
    return { product, store, history, recorded, units, status };
  });
}

/** Essential checks. `considered` leaves out exact copies, which do no harm. */
export function assess(series: SeriesResult[], usable: number, considered: number, frequency: Frequency): DataReport["readiness"] {
  const grade = (share: number) => (share < RULES.readiness.fail_below ? "fail" : share < RULES.readiness.warn_below ? "warn" : "pass");
  const unit = frequency === "daily" ? "days" : frequency === "weekly" ? "weeks" : "months";
  const needed = minHistory(frequency), longest = series.reduce((most, s) => Math.max(most, s.history), 0);
  const used = usable / considered;
  const recorded = total(series.map((s) => s.recorded)) / total(series.map((s) => s.history));
  const ready = series.filter((s) => s.status === "Ready").length;
  const checks: DataReport["readiness"]["checks"] = [
    { name: "Usable rows", status: grade(used), detail: `${percent(used)} of rows could be used` },
    { name: "Length of history", status: longest >= needed ? "pass" : "fail", detail: `${longest} ${unit} of history; at least ${needed} are needed` },
    {
      name: "Missing periods", status: grade(recorded),
      detail: `${percent(recorded)} of ${unit} have a record, counted per product and store${grade(recorded) === "pass" ? "" : ". If a missing row means that nothing was sold, prepare the file that way"}`,
    },
    {
      name: "Products ready", status: ready === 0 ? "fail" : ready < series.length ? "warn" : "pass",
      detail: `${count(ready)} of ${count(series.length)} products in stores can be forecast from their history`,
    },
  ];
  return { ready: checks.every((check) => check.status !== "fail"), checks };
}

/** Demand per date compared with normal, where 1 is normal, so missing rows do not look like a season. */
function demandIndex(series: Sale[][]): Map<number, number> {
  const units = new Map<number, number>(), usual = new Map<number, number>();
  for (const all of series) {
    const rows = all.filter((row) => !row.is_outlier);
    const level = mean(rows.map((row) => row.units));
    for (const row of rows) {
      units.set(row.date, (units.get(row.date) ?? 0) + row.units);
      usual.set(row.date, (usual.get(row.date) ?? 0) + level);
    }
  }
  const dates = [...usual.keys()].filter((date) => usual.get(date)! > 0).sort((a, b) => a - b);
  return new Map(dates.map((date) => [date, units.get(date)! / usual.get(date)!]));
}

function logGamma(x: number): number {
  const parts = [676.5203681218851, -1259.1392167224028, 771.3234287776531, -176.6150291621406, 12.507343278686905, -0.13857109526572012, 9.984369578019572e-6, 1.5056327351493116e-7];
  const t = x + 6.5;
  const series = parts.reduce((sum, part, i) => sum + part / (x + i), 0.9999999999998099);
  return 0.5 * Math.log(2 * Math.PI) + (x - 0.5) * Math.log(t) - t + Math.log(series);
}

/** Regularised incomplete beta function, by its continued fraction. */
function beta(x: number, a: number, b: number): number {
  if (x <= 0) return 0;
  if (x >= 1) return 1;
  if (x > (a + 1) / (a + b + 2)) return 1 - beta(1 - x, b, a);
  const tiny = 1e-300;
  let c = 1, d = 1 / (1 - ((a + b) * x) / (a + 1) || tiny), result = d;
  for (let m = 1; m < 1000; m++) {
    const steps = [(m * (b - m) * x) / ((a + 2 * m - 1) * (a + 2 * m)), (-(a + m) * (a + b + m) * x) / ((a + 2 * m) * (a + 2 * m + 1))];
    const before = result;
    for (const step of steps) {
      d = 1 / (1 + step * d || tiny);
      c = 1 + step / c || tiny;
      result *= c * d;
    }
    if (Math.abs(result / before - 1) < 1e-14) break;
  }
  return (Math.exp(logGamma(a + b) - logGamma(a) - logGamma(b) + a * Math.log(x) + b * Math.log(1 - x)) * result) / a;
}
/** Chance of an F value at least this large when the groups do not differ. */
export const fTest = (f: number, between: number, within: number) => beta(within / (within + between * f), within / 2, between / 2);

/** Tests whether groups such as weekdays differ by more than chance. */
function pattern(values: { group: number; value: number }[], names: string[]): Season & { strength: number } {
  const all = values.map((item) => item.value), average = mean(all);
  const spread = total(all.map((value) => (value - average) ** 2));
  if (Math.sqrt(spread / (all.length - 1)) < 1e-9) return { status: "not found", strength: 0 };
  const groups = [...groupBy(values, (item) => item.group)].sort(([a], [b]) => a - b)
    .map(([group, items]) => ({ group, values: items.map((item) => item.value), mean: mean(items.map((item) => item.value)) }));
  const within = total(groups.map((group) => total(group.values.map((value) => (value - group.mean) ** 2))));
  const n = all.length, k = groups.length;
  const strength = Math.max(1 - within / (n - k) / (spread / (n - 1)), 0);
  const chance = within < 1e-12 * spread ? 0 : fTest((spread - within) / (k - 1) / (within / (n - k)), k - 1, n - k);
  const rules = RULES.seasonality;
  if (!(chance <= rules.possible_p_value && strength >= rules.min_strength)) return { status: "not found", strength: round(strength, 3) };
  const high = groups.reduce((best, group) => (group.mean > best.mean ? group : best));
  const low = groups.reduce((best, group) => (group.mean < best.mean ? group : best));
  return {
    status: chance <= rules.max_p_value ? "found" : "possible", strength: round(strength, 3),
    highest: names[high.group], highest_vs_average: round(high.mean / average - 1, 3),
    lowest: names[low.group], lowest_vs_average: round(low.mean / average - 1, 3),
  };
}

/** Looks for a pattern within the week and within the year, in all sales together. */
export function findSeasons(series: Sale[][], frequency: Frequency): DataReport["seasonality"] {
  const rules = RULES.seasonality;
  const seasons: DataReport["seasonality"] = { weekly: { status: "not applicable" }, yearly: { status: "not enough history" } };
  const index = demandIndex(series);
  if (!index.size) return seasons;
  const dates = [...index.keys()];
  if (frequency === "daily") {
    // Dividing by the surrounding week removes trends and longer seasons.
    const ratios: { group: number; value: number }[] = [];
    for (const [date, value] of index) {
      const near: number[] = [];
      for (let day = date - 3; day <= date + 3; day++) { const found = index.get(day); if (found !== undefined) near.push(found); }
      const level = mean(near);
      if (near.length >= 5 && level > 0) ratios.push({ group: (((date + 3) % 7) + 7) % 7, value: value / level });
    }
    seasons.weekly = { status: "not enough history" };
    const counts = [...groupBy(ratios, (ratio) => ratio.group).values()].map((group) => group.length);
    if (counts.length >= 5 && counts.every((n) => n >= rules.min_weeks)) seasons.weekly = pattern(ratios, WEEKDAYS);
  }

  const monthOf = (date: number) => { const d = new Date(date * 86_400_000); return d.getUTCFullYear() * 12 + d.getUTCMonth(); };
  const byMonth = groupBy(dates, monthOf);
  // The first and last month may be cut short, so they need about as many dates as the rest.
  const usual = median([...byMonth.values()].map((group) => group.length));
  const months = new Map<number, number>();
  for (const [month, group] of byMonth) if (group.length >= 0.8 * usual) months.set(month, mean(group.map((date) => index.get(date)!)));
  if (months.size < rules.min_months) return seasons;
  // Dividing by the surrounding year removes rises and falls that are not seasonal. Half weights
  // at both ends keep the average centred on the month itself.
  const ratios: { group: number; value: number }[] = [];
  for (const [month, value] of months) {
    let level = 0;
    for (let step = -6; step <= 6; step++) level += (months.get(month + step) ?? NaN) * (Math.abs(step) === 6 ? 0.5 : 1);
    if (level > 0) ratios.push({ group: month % 12, value: value / (level / 12) });
  }
  const counts = groupBy(ratios, (ratio) => ratio.group);
  if (counts.size === 12 && [...counts.values()].every((group) => group.length >= 2)) seasons.yearly = pattern(ratios, MONTHS);
  return seasons;
}

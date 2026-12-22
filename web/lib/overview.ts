import raw from "@/data/overview.json";

export type Metric = "revenue" | "units";
type Series = Record<Metric, number[]>;
export type TopProduct = { item: string; units: number; revenue: number; previousRevenue: number };

export type Overview = {
  weeks: string[];
  lastDay: string;
  recentWeeks: number;
  stores: string[];
  productsByCategory: Record<string, number>;
  weekly: Record<string, Record<string, Series>>;
  weekday: Record<string, Record<string, number[]>>;
  topProducts: Record<string, Record<string, TopProduct[]>>;
  quality: { rows: number; zeroSalesShare: number; duplicatesRemoved: number };
};

export const overview = raw as Overview;
export const ALL = "ALL";
export const categories = Object.keys(overview.productsByCategory);

const sum = (values: number[]) => values.reduce((total, value) => total + value, 0);

function addSeries(series: number[][]): number[] {
  return series[0].map((_, index) => sum(series.map((values) => values[index])));
}

const pick = (choice: string, options: string[]) => (choice === ALL ? options : [choice]);

/** Weekly totals over every week for the chosen store and category. */
export function weeklyTotals(store: string, category: string, metric: Metric): number[] {
  return addSeries(
    pick(store, overview.stores).flatMap((s) =>
      pick(category, categories).map((c) => overview.weekly[s][c][metric]),
    ),
  );
}

export function weekdayAverages(store: string, category: string): number[] {
  return addSeries(
    pick(store, overview.stores).flatMap((s) =>
      pick(category, categories).map((c) => overview.weekday[s][c]),
    ),
  );
}

/** Total for the last `weeks`, and change against the equally long period before it. */
export function periodTotal(values: number[], weeks: number) {
  const current = sum(values.slice(-weeks));
  const hasPrevious = values.length >= weeks * 2;
  const previous = hasPrevious ? sum(values.slice(-weeks * 2, -weeks)) : null;
  return { current, previous, change: previous ? current / previous - 1 : null };
}

export function topProducts(store: string, category: string): TopProduct[] {
  // Each category list holds its own leaders, so merging them keeps the overall leaders.
  return pick(category, categories)
    .flatMap((c) => overview.topProducts[store][c])
    .sort((a, b) => b.revenue - a.revenue)
    .slice(0, 8);
}

export const categoryName = (id: string) => id.charAt(0) + id.slice(1).toLowerCase();

const compactFormat = new Intl.NumberFormat("en-US", {
  notation: "compact",
  maximumFractionDigits: 1,
});
const fullFormat = new Intl.NumberFormat("en-US", { maximumFractionDigits: 0 });
export const compact = (value: number, metric: Metric) =>
  (metric === "revenue" ? "$" : "") + compactFormat.format(value);
export const full = (value: number, metric: Metric) =>
  (metric === "revenue" ? "$" : "") + fullFormat.format(value);
export const percent = (value: number) =>
  `${value > 0 ? "+" : value < 0 ? "−" : ""}${Math.abs(value * 100).toFixed(1)}%`;

export function formatDate(iso: string, withDay = true) {
  return new Date(`${iso}T00:00:00Z`).toLocaleDateString("en-GB", {
    day: withDay ? "numeric" : undefined,
    month: "short",
    year: "numeric",
    timeZone: "UTC",
  });
}

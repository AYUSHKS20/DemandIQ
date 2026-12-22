/**
 * Inventory maths for live assumptions. Mirrors src/optimization in Python;
 * tests/inventory.test.ts compares both on every exported product.
 */

export type Assumptions = {
  lead_time_days: number;
  lead_time_std: number;
  service_level: number;
  order_cost: number;
  unit_cost_share: number;
  holding_rate: number;
  stockout_penalty_share: number;
};
export type RiskRules = {
  overstock_cover_days: number;
  reorder_soon_days: number;
  dead_stock_days: number;
  slow_units_per_week: number;
};
export const LEVELS = ["Critical", "High", "Medium", "Low"] as const;
export type Level = (typeof LEVELS)[number];
export type Signal = "No recent sales" | "Falling" | "Rising" | "Slow" | "";

const KNOTS = [0, 7, 14, 30, 60];

/** Inverse normal distribution (Acklam's approximation, error below 1.2e-9). */
export function serviceFactor(p: number): number {
  if (!(p >= 0.5 && p < 1)) throw new RangeError("service level must be at least 0.5 and below 1");
  const a = [-39.69683028665376, 220.9460984245205, -275.9285104469687, 138.357751867269, -30.66479806614716, 2.506628277459239];
  const b = [-54.47609879822406, 161.5858368580409, -155.6989798598866, 66.80131188771972, -13.28068155288572];
  const c = [-0.007784894002430293, -0.3223964580411365, -2.400758277161838, -2.549732539343734, 4.374664141464968, 2.938163982698783];
  const d = [0.007784695709041462, 0.3224671290700398, 2.445134137142996, 3.754408661907416];
  if (p > 1 - 0.02425) {
    const q = Math.sqrt(-2 * Math.log(1 - p));
    return -(((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / ((((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1);
  }
  const q = p - 0.5;
  const r = q * q;
  return ((((((a[0] * r + a[1]) * r + a[2]) * r + a[3]) * r + a[4]) * r + a[5]) * q) / (((((b[0] * r + b[1]) * r + b[2]) * r + b[3]) * r + b[4]) * r + 1);
}

/** Expected demand over any number of days, from totals for 7, 14, 30 and 60 days. */
export function demandOver(days: number, totals: number[]): number {
  const k = KNOTS.findIndex((knot) => knot >= days) - 1;
  const before = k === 0 ? 0 : totals[k - 1];
  return before + ((days - KNOTS[k]) / (KNOTS[k + 1] - KNOTS[k])) * (totals[k] - before);
}

export type StockInput = { onHand: number; onOrder: number; expected: number[]; upper: number[]; price: number };

export function assessStock(item: StockInput, a: Assumptions, rules: RiskRules) {
  const lead = a.lead_time_days;
  const leadDemand = demandOver(lead, item.expected);
  const daily = leadDemand / lead;
  const monthlyRate = item.expected[2] / 30;
  const gaps = item.expected.map((value, i) => Math.max(item.upper[i] - value, 0));
  const gap = lead < 7 ? gaps[0] * Math.sqrt(lead / 7) : demandOver(lead, gaps);
  const z = serviceFactor(a.service_level);
  const safety = Math.sqrt(((gap * z) / serviceFactor(0.95)) ** 2 + (z * daily * a.lead_time_std) ** 2);
  const reorderAt = leadDemand + safety;
  const unitCost = item.price * a.unit_cost_share;
  const batch = Math.max(Math.sqrt((2 * monthlyRate * 365 * a.order_cost) / (unitCost * a.holding_rate)), 1);
  const position = item.onHand + item.onOrder;
  const active = item.expected[2] > 0;
  const daysToReorder = daily > 0 ? Math.max(position - reorderAt, 0) / daily : Infinity;

  let level: Level = "Low";
  if (active) {
    if (item.onHand <= 0 || position < leadDemand) level = "Critical";
    else if (position <= reorderAt) level = "High";
    else if (daysToReorder <= rules.reorder_soon_days) level = "Medium";
  }
  const quantity = active && position <= reorderAt ? Math.max(Math.ceil(reorderAt + batch - position), 0) : 0;
  return {
    level, safety, reorderAt, batch, position, quantity, daysToReorder, daily, unitCost,
    target: reorderAt + batch,
    coverDays: monthlyRate > 0 ? item.onHand / monthlyRate : Infinity,
    excess: Math.floor(Math.max(item.onHand - rules.overstock_cover_days * monthlyRate, 0)),
    orderValue: quantity ? quantity * unitCost + a.order_cost : 0,
  };
}
export type Assessment = ReturnType<typeof assessStock>;

export function demandSignal(
  item: { last28: number; previous84: number; mean91: number; std91: number; daysSinceSale: number },
  rules: RiskRules,
): Signal {
  const usual = item.previous84 / 3;
  const noise = Math.max(item.mean91 > 0 ? item.std91 ** 2 / item.mean91 : 1, 1);
  const score = (item.last28 - usual) / Math.sqrt(Math.max(usual * noise, 1));
  if (item.daysSinceSale >= rules.dead_stock_days) return "No recent sales";
  if (item.last28 <= 0.7 * usual && score < -2.5) return "Falling";
  if (item.last28 >= 1.4 * usual && score > 2.5) return "Rising";
  return item.mean91 * 7 < rules.slow_units_per_week ? "Slow" : "";
}

/** A class for every product: revenue rank (ABC) and weekly demand stability (XYZ). */
export function classify(
  revenue: number[], variation: (number | null)[], abc: number[], xyz: number[],
): string[] {
  const total = revenue.reduce((sum, value) => sum + value, 0);
  const order = revenue.map((_, i) => i).sort((i, j) => revenue[j] - revenue[i]);
  const result: string[] = new Array(revenue.length);
  let before = 0;
  for (const i of order) {
    const share = total > 0 ? before / total : 1;
    const letter = revenue[i] <= 0 ? "C" : share < abc[0] ? "A" : share < abc[1] ? "B" : "C";
    const v = variation[i];
    result[i] = letter + (v !== null && v <= xyz[0] ? "X" : v !== null && v <= xyz[1] ? "Y" : "Z");
    before += revenue[i];
  }
  return result;
}

/**
 * Orders to place first when money is limited. Ranks whole orders by the stockout cost they
 * are expected to avoid in the next 30 days per dollar spent, then fills the budget.
 */
export function withinBudget<T extends { item: string; quantity: number; orderValue: number; position: number; expected: number[]; price: number }>(
  rows: T[], budget: number, a: Assumptions,
): Set<string> {
  const value = (row: T) => {
    const short = Math.min(Math.max(row.expected[2] - row.position, 0), row.quantity);
    return (short * row.price * (1 - a.unit_cost_share + a.stockout_penalty_share)) / row.orderValue;
  };
  const chosen = new Set<string>();
  let left = budget;
  const due = rows.filter((row) => row.quantity > 0 && row.orderValue > 0).map((row) => ({ row, value: value(row) }));
  for (const { row } of due.sort((x, y) => y.value - x.value)) {
    if (row.orderValue > left) continue;
    chosen.add(row.item);
    left -= row.orderValue;
  }
  return chosen;
}

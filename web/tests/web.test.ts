import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { assessStock, classify, demandOver, demandSignal, LEVELS, serviceFactor, withinBudget } from "../lib/inventory.ts";
import { checkSales, weekdayForecast, weekdayTest } from "../lib/upload.ts";
import { findByName, mappingProblem } from "../lib/workspace.ts";

const read = (path: string) => JSON.parse(readFileSync(new URL(path, import.meta.url), "utf8"));
const info = read("../data/inventory.json");

test("risk counts match the Python export for every store and category", () => {
  let checked = 0;
  for (const [store, groups] of Object.entries<Record<string, Record<string, number>>>(info.counts)) {
    const c = read(`../public/data/items/${store}.json`);
    const seen: Record<string, Record<string, number>> = {};
    c.item.forEach((item: string, i: number) => {
      const row = { onHand: c.onHand[i], onOrder: c.onOrder[i], expected: c.expected[i], upper: c.upper[i], price: c.price[i] };
      const result = assessStock(row, info.assumptions, info.rules);
      const signal = demandSignal({ last28: c.last28[i], previous84: c.previous84[i], mean91: c.mean91[i], std91: c.std91[i], daysSinceSale: c.daysSinceSale[i] }, info.rules);
      const counts = (seen[item.split("_")[0]] ??= { Critical: 0, High: 0, Medium: 0, Low: 0, overstocked: 0, rising: 0, falling: 0, noRecentSales: 0 });
      counts[result.level]++;
      if (result.excess > 0) counts.overstocked++;
      if (signal === "Rising") counts.rising++;
      if (signal === "Falling") counts.falling++;
      if (signal === "No recent sales") counts.noRecentSales++;
      checked++;
    });
    for (const [category, expected] of Object.entries(groups))
      for (const key of [...LEVELS, "overstocked", "rising", "falling", "noRecentSales"])
        assert.equal(seen[category][key], expected[key], `${store} ${category} ${key}`);
  }
  assert.equal(checked, 30490);
});

test("order quantities match the Python export", () => {
  assert.ok(info.urgent.length > 0);
  for (const row of info.urgent) {
    const c = read(`../public/data/items/${row.store}.json`);
    const i = c.item.indexOf(row.item);
    const result = assessStock({ onHand: c.onHand[i], onOrder: c.onOrder[i], expected: c.expected[i], upper: c.upper[i], price: c.price[i] }, info.assumptions, info.rules);
    assert.equal(result.quantity, row.order, `${row.store} ${row.item}`);
    assert.equal(result.level, "Critical");
  }
});

test("service factor and demand interpolation", () => {
  assert.ok(Math.abs(serviceFactor(0.95) - 1.6448536) < 1e-6);
  assert.ok(Math.abs(serviceFactor(0.99) - 2.3263479) < 1e-6);
  assert.throws(() => serviceFactor(1));
  assert.deepEqual([3.5, 7, 10.5, 22, 60].map((d) => demandOver(d, [7, 21, 53, 113])), [3.5, 7, 14, 37, 113]);
});

test("ABC-XYZ classes match the Python rules", () => {
  assert.deepEqual(classify([5, 700, 100, 0, 150, 45], [0.2, 0.5, 0.8, null, 1.4, 0.1], [0.8, 0.95], [0.5, 1]), ["CX", "AX", "BY", "CZ", "AZ", "CX"]);
});

test("a budget funds the orders that avoid most stockout cost per dollar", () => {
  const row = (item: string, position: number, orderValue: number) => ({ item, position, orderValue, quantity: 10, expected: [5, 10, 20, 40], price: 2 });
  const rows = [row("covered", 19, 10), row("empty", 0, 10), row("pricey", 0, 60)];
  assert.deepEqual([...withinBudget(rows, 20, info.assumptions)], ["empty", "pricey", "covered"].filter((i) => i !== "pricey"));
  assert.equal(withinBudget(rows, 5, info.assumptions).size, 0);
});

test("upload check reports bad rows and keeps good ones", () => {
  const report = checkSales('\uFEFFDate,Product,Store,Units,Price\r\n2026-01-01,"Milk, 1L",S1,5,2\r\n2026-01-01,"Milk, 1L",S1,5,2\r\n2026-01-01,"Milk, 1L",S1,6,2\r\n2026-02-30,Bread,S1,1,1\r\n2026-01-03,Bread,S1,-2,1\r\n2026-01-03,Bread,S1,,1\r\n2026-01-04,Bread,S1,3,\r\n');
  assert.equal(report.rows, 7);
  assert.equal(report.valid, 2);
  assert.equal(report.duplicates, 1);
  assert.equal(report.problems.reduce((t, p) => t + p.rows, 0), 4);
  assert.equal(report.missingDays, 2);
  assert.deepEqual(report.daily.map((d) => d.units), [5, null, null, 3]);
  assert.throws(() => checkSales("day,item\n1,2"), /Missing columns: date, product, store, units/);
  assert.throws(() => checkSales(""), /no data rows/);
});

test("weekday forecast repeats a weekly pattern", () => {
  const units = Array.from({ length: 70 }, (_, i) => (i % 7) + 1);
  assert.deepEqual(weekdayForecast(units, 9), [1, 2, 3, 4, 5, 6, 7, 1, 2]);
  assert.equal(weekdayTest(units), 0);
  assert.equal(weekdayTest(units.slice(0, 40)), null);
});

test("days without a record are skipped, not counted as zero", () => {
  const units = Array.from({ length: 70 }, (_, i) => (i % 7 === 6 ? null : (i % 7) + 1));
  units[63] = null; // the latest first weekday is missing, so earlier ones are used
  assert.deepEqual(weekdayForecast(units, 7), [1, 2, 3, 4, 5, 6, null]);
  assert.equal(weekdayTest(units), 0);
  assert.equal(weekdayTest(units.map((v, i) => (i >= 42 && i % 3 ? null : v))), null);
});

test("a file can be saved only when its columns are clear", () => {
  const field = (key: string, required: boolean) => ({ key, label: key.toUpperCase(), required, column: null });
  const fields = [field("date", true), field("units", true), field("price", false)];
  assert.match(mappingProblem(fields, { date: "Day", units: "" }), /UNITS/);
  assert.match(mappingProblem(fields, { date: "Day", units: "Qty", price: "Qty" }), /two fields/);
  assert.equal(mappingProblem(fields, { date: "Day", units: "Qty", price: "" }), "");
});

test("dataset names match as the API matches them", () => {
  const shop = { id: 1, name: "My Shop", source: "business" as const, versions: [] };
  assert.equal(findByName([shop], "  my   shop "), shop);
  assert.equal(findByName([shop], "my shop 2"), undefined);
});

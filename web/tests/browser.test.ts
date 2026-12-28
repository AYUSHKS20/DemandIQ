/** The browser must clean files exactly as Python does. Cases come from scripts/export_workspace_cases.py. */
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { chooseColumns } from "../lib/browser/columns.ts";
import { prepare, type Sale } from "../lib/browser/prepare.ts";
import { DataProblem, readTable } from "../lib/browser/read.ts";
import { fixed, RULES } from "../lib/browser/readiness.ts";
import { isoDay } from "../lib/browser/values.ts";

const path = process.env.WORKSPACE_CASES ?? new URL("./workspace-cases.json", import.meta.url);
const { today, rules, cases } = JSON.parse(readFileSync(path, "utf8"));
const DATES = ["date", "order_date", "delivery_date"];

/** Equal, except that sums of decimals may differ in the last digits. */
function same(actual: unknown, expected: unknown, where: string): void {
  if (typeof actual === "number" && typeof expected === "number") {
    assert.ok(Math.abs(actual - expected) <= 1e-9 * Math.max(1, Math.abs(expected)), `${where}: ${actual} is not ${expected}`);
  } else if (Array.isArray(expected) && Array.isArray(actual)) {
    assert.equal(actual.length, expected.length, `${where} length: ${JSON.stringify(actual).slice(0, 400)} is not ${JSON.stringify(expected).slice(0, 400)}`);
    expected.forEach((item, i) => same(actual[i], item, `${where}[${i}]`));
  } else if (expected && typeof expected === "object" && actual && typeof actual === "object") {
    assert.deepEqual(Object.keys(actual).sort(), Object.keys(expected).sort(), where);
    for (const [key, value] of Object.entries(expected)) same((actual as Record<string, unknown>)[key], value, `${where}.${key}`);
  } else assert.equal(actual, expected, where);
}

test("limits match configs/workspace.yaml", () => assert.deepEqual(RULES, rules));

test("numbers are rounded as in Python", () => {
  assert.deepEqual([fixed(0.25, 1), fixed(0.75, 1), fixed(0.03125, 4), fixed(99.95, 1), fixed(2.5, 0), fixed(-0.25, 1)], ["0.2", "0.8", "0.0312", "100.0", "2", "-0.2"]);
});

for (const item of cases) {
  test(`same result as Python: ${item.name}`, async () => {
    const run = async () => {
      const table = await readTable(item.file, new Uint8Array(Buffer.from(item.content, "base64")), item.sheet ?? "");
      return { table, prepared: prepare(table, chooseColumns(table, item.columns), item.options, Date.parse(today) / 86_400_000) };
    };
    if (item.error) {
      await assert.rejects(run, (error) => {
        assert.ok(error instanceof DataProblem, String(error));
        assert.equal(error.option, item.option);
        if (!item.error.startsWith("No column chosen")) assert.equal(error.message, item.error);
        return true;
      });
      return;
    }
    const { table, prepared } = await run();
    assert.equal(table.headerRow, item.header_row);
    assert.deepEqual(table.sheets, item.sheets);
    same(prepared.report, item.report, "report");
    const value = (sale: Sale, column: string) => {
      const found = sale[column as keyof Sale] ?? null;
      return DATES.includes(column) && typeof found === "number" ? isoDay(found) : found;
    };
    if (item.sales) same(prepared.sales.map((sale) => item.sales_columns.map((column: string) => value(sale, column))), item.sales, "sales");
    same(prepared.sales.reduce((sum, sale) => sum + sale.units, 0), item.units, "units");
    same(prepared.setAside.map((row) => [row.row, row.reason, ...row.cells]), item.set_aside, "set aside");
    same(prepared.changes.map((c) => [c.row, c.field, c.before, c.after, c.reason]), item.changes, "changes");
    same(prepared.gaps.map((g) => [g.product, g.store, isoDay(g.from), isoDay(g.to), g.periods]), item.gaps, "gaps");
    same(prepared.series.map((s) => [s.product, s.store, s.history, s.recorded, s.units, s.status]), item.series, "series");
  });
}

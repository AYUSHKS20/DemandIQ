"use client";

import { useEffect, useMemo, useState } from "react";
import inventoryData from "@/data/inventory.json";
import { type Assumptions, assessStock, demandSignal, type RiskRules } from "@/lib/inventory";

type Columns = {
  item: string[]; price: number[]; mean91: number[]; std91: number[]; last28: number[];
  previous84: number[]; daysSinceSale: number[]; revenue: number[]; variation: (number | null)[];
  p50: number[][]; p80: number[][]; p90: number[][]; history: number[][]; expected: number[][]; lower: number[][]; upper: number[][];
  weekExpected: number[][]; weekLower: number[][]; weekUpper: number[][];
  onHand?: number[]; onOrder?: number[];
};
export type Item = {
  item: string; category: string; price: number; mean91: number; std91: number; last28: number;
  previous84: number; daysSinceSale: number; revenue: number; variation: number | null;
  p50: number[]; p80: number[]; p90: number[]; history: number[]; expected: number[]; lower: number[]; upper: number[];
  weekExpected: number[]; weekLower: number[]; weekUpper: number[]; onHand: number; onOrder: number;
};
export type StockEdit = { onHand: number; onOrder: number };

export const inventoryInfo = inventoryData;
export const defaults: Assumptions = inventoryData.assumptions;
export const rules: RiskRules = inventoryData.rules;

const cache = new Map<string, Promise<Item[]>>();

async function fetchItems(scope: string): Promise<Item[]> {
  const response = await fetch(`/data/items/${scope}.json`);
  if (!response.ok) throw new Error(`Could not load products (${response.status})`);
  const c = (await response.json()) as Columns;
  return c.item.map((item, i) => ({
    item, category: item.split("_")[0], price: c.price[i], mean91: c.mean91[i], std91: c.std91[i],
    last28: c.last28[i], previous84: c.previous84[i], daysSinceSale: c.daysSinceSale[i],
    revenue: c.revenue[i], variation: c.variation[i], history: c.history[i], expected: c.expected[i],
    p50: c.p50[i], p80: c.p80[i], p90: c.p90[i], lower: c.lower[i], upper: c.upper[i], weekExpected: c.weekExpected[i], weekLower: c.weekLower[i],
    weekUpper: c.weekUpper[i], onHand: c.onHand?.[i] ?? 0, onOrder: c.onOrder?.[i] ?? 0,
  }));
}

export function useItems(scope: string) {
  const [state, setState] = useState<{ scope: string; items: Item[] | null; error: string }>({ scope: "", items: null, error: "" });
  useEffect(() => {
    let current = true;
    if (!cache.has(scope)) cache.set(scope, fetchItems(scope));
    cache.get(scope)!.then(
      (items) => current && setState({ scope, items, error: "" }),
      (error: Error) => {
        cache.delete(scope);
        if (current) setState({ scope, items: null, error: error.message });
      },
    );
    return () => { current = false; };
  }, [scope]);
  // Never show the previous store's products under the new store's name.
  return state.scope === scope ? state : { scope, items: null, error: "" };
}

/** State kept in this browser only. Falls back to memory when storage is blocked. */
export function useSaved<T>(key: string, initial: T): [T, (value: T) => void] {
  const [value, setValue] = useState(initial);
  useEffect(() => {
    try {
      const saved = localStorage.getItem(key);
      if (saved) setValue(JSON.parse(saved) as T);
    } catch { /* keep the initial value */ }
  }, [key]);
  return [value, (next) => {
    setValue(next);
    try { localStorage.setItem(key, JSON.stringify(next)); } catch { /* memory only */ }
  }];
}

export type StockRow = Item & ReturnType<typeof assessStock> & { signal: string; edited: boolean };

export function useStock(store: string) {
  const { items, error } = useItems(store);
  const [assumptions, setAssumptions] = useSaved("demandiq-assumptions", defaults);
  const [edits, setEdits] = useSaved<Record<string, StockEdit>>("demandiq-stock", {});
  const rows = useMemo<StockRow[] | null>(() => items && items.map((item) => {
    const edit = edits[`${store}/${item.item}`];
    const stocked = edit ? { ...item, ...edit } : item;
    return { ...stocked, ...assessStock(stocked, assumptions, rules), signal: demandSignal(item, rules), edited: Boolean(edit) };
  }), [items, edits, assumptions, store]);
  const editStock = (item: string, edit: StockEdit | null) => {
    const next = { ...edits };
    if (edit) next[`${store}/${item}`] = edit;
    else delete next[`${store}/${item}`];
    setEdits(next);
  };
  return { rows, error, assumptions, setAssumptions, editStock };
}

export function downloadCsv(name: string, header: string[], rows: (string | number)[][], notes: string[]) {
  const cell = (value: string | number) => {
    const text = String(value);
    return /[",\n]/.test(text) ? `"${text.replaceAll('"', '""')}"` : text;
  };
  const lines = [...notes.map((note) => cell(`# ${note}`)), ...[header, ...rows].map((row) => row.map(cell).join(","))];
  const link = document.createElement("a");
  link.href = URL.createObjectURL(new Blob([lines.join("\n")], { type: "text/csv" }));
  link.download = name;
  link.click();
  URL.revokeObjectURL(link.href);
}

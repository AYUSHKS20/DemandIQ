"use client";

import { useState } from "react";
import { CategorySelect, DataTable, Loading, PageHead, storeName, StoreSelect } from "@/components/ui";
import { classify } from "@/lib/inventory";
import { downloadCsv, inventoryInfo, type Item, useItems } from "@/lib/items";
import { ALL, compact, formatDate, full } from "@/lib/overview";

const LETTERS = ["A", "B", "C"];
const STABILITY = ["X", "Y", "Z"];
const POLICY: Record<string, string> = {
  AX: "Automate orders with low safety stock",
  AY: "Review weekly; safety stock from the forecast range",
  AZ: "Review closely; high safety stock or faster supply",
  BX: "Automate orders",
  BY: "Review every two weeks",
  BZ: "Order to the upper forecast range; review monthly",
  CX: "Order in larger, less frequent batches",
  CY: "Order in batches; keep safety stock low",
  CZ: "Order on demand, or consider dropping",
};
type Row = Item & { group: string; share: number };

export function ProductClasses() {
  const [store, setStore] = useState(ALL);
  const [category, setCategory] = useState(ALL);
  const [abc, setAbc] = useState(inventoryInfo.classification.abc);
  const [xyz, setXyz] = useState(inventoryInfo.classification.xyz);
  const [group, setGroup] = useState("");
  const { items, error } = useItems(store);

  const chosen = (items ?? []).filter((item) => category === ALL || item.category === category);
  const total = chosen.reduce((t, item) => t + item.revenue, 0);
  const classes = classify(chosen.map((i) => i.revenue), chosen.map((i) => i.variation), abc, xyz);
  const rows: Row[] = chosen.map((item, i) => ({ ...item, group: classes[i], share: total ? item.revenue / total : 0 }));
  const cell = (name: string) => {
    const members = rows.filter((row) => row.group === name);
    return { count: members.length, share: members.reduce((t, row) => t + row.share, 0) };
  };
  const shown = group ? rows.filter((row) => row.group === group) : rows;
  const slider = (label: string, value: number, min: number, max: number, onChange: (v: number) => void, show: string) => (
    <label>{label}: {show}
      <input type="range" min={min} max={max} step={0.01} value={value} onChange={(e) => onChange(Number(e.target.value))} />
    </label>
  );
  const pct = (v: number) => `${Math.round(v * 100)}%`;
  const save = () => downloadCsv(`demandiq-classes-${store}.csv`,
    ["product", "class", "revenue_52w_usd", "revenue_share", "weekly_variation", "suggested_policy"],
    rows.map((r) => [r.item, r.group, r.revenue, r.share.toFixed(5), r.variation ?? "no sales", POLICY[r.group]]),
    [`DemandIQ ABC-XYZ, ${storeName(store)}, 52 weeks to ${inventoryInfo.asOf}`, `ABC limits ${abc.join(", ")}; XYZ limits ${xyz.join(", ")}`]);

  return (
    <>
      <PageHead title="Product analytics" action={<button className="secondary" disabled={!items} onClick={save}>Download CSV</button>}>
        ABC-XYZ classes from real sales in the 52 weeks to {formatDate(inventoryInfo.asOf)}
      </PageHead>
      <div className="filters">
        <StoreSelect value={store} onChange={setStore} />
        <CategorySelect value={category} onChange={setCategory} />
        {slider("A: top share of revenue", abc[0], 0.5, 0.9, (v) => setAbc([v, Math.max(abc[1], +(v + 0.01).toFixed(2))]), pct(abc[0]))}
        {slider("B: up to", abc[1], 0.51, 0.99, (v) => setAbc([Math.min(abc[0], +(v - 0.01).toFixed(2)), v]), pct(abc[1]))}
        {slider("X: variation up to", xyz[0], 0.1, 1.5, (v) => setXyz([v, Math.max(xyz[1], +(v + 0.01).toFixed(2))]), xyz[0].toFixed(2))}
        {slider("Y: variation up to", xyz[1], 0.11, 3, (v) => setXyz([Math.min(xyz[0], +(v - 0.01).toFixed(2)), v]), xyz[1].toFixed(2))}
      </div>
      {!items ? <Loading error={error} /> : (
        <>
          <section className="card">
            <h2>Value against stability</h2>
            <p className="muted">Each box shows products and their share of revenue. Darker means more revenue. Select a box to filter the table.</p>
            <div className="matrix">
              <span />{STABILITY.map((s) => <b key={s}>{s}<small>{{ X: "Stable", Y: "Variable", Z: "Erratic" }[s]}</small></b>)}
              {LETTERS.flatMap((letter) => [
                <b key={letter}>{letter}<small>{{ A: "High value", B: "Medium value", C: "Low value" }[letter]}</small></b>,
                ...STABILITY.map((s) => {
                  const name = letter + s;
                  const { count, share } = cell(name);
                  return (
                    <button key={name} aria-pressed={group === name} onClick={() => setGroup(group === name ? "" : name)}
                      style={{ background: `color-mix(in srgb, var(--accent) ${Math.round(6 + Math.min(share, 0.6) * 60)}%, var(--surface))` }}>
                      <strong>{full(count, "units")}</strong><span>{(share * 100).toFixed(1)}% of revenue</span><small>{POLICY[name]}</small>
                    </button>
                  );
                }),
              ])}
            </div>
          </section>
          <section className="card spaced">
            <div className="card-head">
              <h2>{group ? `${group} products` : "All products"}, {compact(shown.reduce((t, r) => t + r.revenue, 0), "revenue")} revenue</h2>
              {group && <button className="secondary" onClick={() => setGroup("")}>Show all</button>}
            </div>
            <DataTable rows={shown} sortBy={{ key: "revenue", down: true }} empty="No products match." columns={[
              { key: "item", label: "Product", render: (r) => r.item, sort: (r) => r.item },
              { key: "group", label: "Class", render: (r) => r.group, sort: (r) => r.group },
              { key: "revenue", label: "Revenue", number: true, render: (r) => full(r.revenue, "revenue"), sort: (r) => r.revenue },
              { key: "share", label: "Share", number: true, render: (r) => `${(r.share * 100).toFixed(2)}%`, sort: (r) => r.share },
              { key: "variation", label: "Weekly variation", number: true, render: (r) => r.variation?.toFixed(2) ?? "No sales", sort: (r) => r.variation ?? 1e9 },
              { key: "policy", label: "Suggested policy", render: (r) => <span className="wrap">{POLICY[r.group]}</span> },
            ]} />
          </section>
        </>
      )}
    </>
  );
}

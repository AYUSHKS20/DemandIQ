"use client";

import { useState } from "react";
import { CategorySelect, DataTable, Kpi, Loading, PageHead, RiskBadge, storeName, StoreSelect } from "@/components/ui";
import { type Assumptions, LEVELS, withinBudget } from "@/lib/inventory";
import { forecast } from "@/lib/forecast";
import { defaults, downloadCsv, inventoryInfo, type StockEdit, type StockRow, useStock } from "@/lib/items";
import { ALL, compact, formatDate, full } from "@/lib/overview";

type Field = { key: keyof Assumptions; label: string; unit: string; min: number; max: number; step: number; scale?: number };
const fields: Field[] = [
  { key: "lead_time_days", label: "Supplier lead time", unit: "days", min: 1, max: 60, step: 1 },
  { key: "lead_time_std", label: "Lead time variation", unit: "days", min: 0, max: 30, step: 0.5 },
  { key: "service_level", label: "Target service level", unit: "%", min: 50, max: 99.9, step: 0.5, scale: 100 },
  { key: "order_cost", label: "Cost per order", unit: "USD", min: 0, max: 1000, step: 0.5 },
  { key: "unit_cost_share", label: "Product cost", unit: "% of price", min: 1, max: 100, step: 1, scale: 100 },
  { key: "holding_rate", label: "Yearly holding cost", unit: "% of cost", min: 1, max: 200, step: 1, scale: 100 },
];

function NumberField({ field, value, onCommit }: { field: Field; value: number; onCommit: (v: number) => void }) {
  const shown = String(+(value * (field.scale ?? 1)).toFixed(4));
  const [draft, setDraft] = useState<string | null>(null);
  const number = Number(draft ?? shown);
  const valid = (draft ?? shown).trim() !== "" && Number.isFinite(number) && number >= field.min && number <= field.max;
  return (
    <label>{field.label} ({field.unit})
      <input
        type="number" min={field.min} max={field.max} step={field.step} value={draft ?? shown} aria-invalid={!valid}
        onChange={(e) => {
          setDraft(e.target.value);
          const next = Number(e.target.value);
          if (e.target.value.trim() !== "" && next >= field.min && next <= field.max) onCommit(next / (field.scale ?? 1));
        }}
        onBlur={() => valid && setDraft(null)}
      />
      {!valid && <span className="error" role="alert">Enter {field.min} to {field.max}</span>}
    </label>
  );
}

function StockEditor({ row, onSave }: { row: StockRow; onSave: (edit: StockEdit | null) => void }) {
  const stock = (key: keyof StockEdit, label: string) => (
    <NumberField key={`${row.item}-${key}`} field={{ key: "order_cost", label, unit: "units", min: 0, max: 1_000_000, step: 1 }} value={row[key]}
      onCommit={(v) => onSave({ onHand: row.onHand, onOrder: row.onOrder, [key]: v })} />
  );
  const when = row.quantity ? "Now" : row.daily > 0 ? `In about ${Math.ceil(row.daysToReorder)} days` : "Not needed";
  return (
    <div className="editor">
      <div className="filters">{stock("onHand", "Current stock")}{stock("onOrder", "Incoming stock")}
        {row.edited && <button className="secondary" onClick={() => onSave(null)}>Use simulated stock</button>}
      </div>
      <dl className="facts">
        <div><dt>Order</dt><dd>{row.quantity ? `${full(row.quantity, "units")} units` : "Nothing yet"}</dd></div>
        <div><dt>When</dt><dd>{when}</dd></div>
        <div><dt>Order cost</dt><dd>{row.quantity ? `$${row.orderValue.toFixed(2)}` : "$0"}</dd></div>
        <div><dt>Expected demand in lead time</dt><dd>{(row.reorderAt - row.safety).toFixed(1)}</dd></div>
        <div><dt>Safety stock</dt><dd>{row.safety.toFixed(1)}</dd></div>
        <div><dt>Reorder point</dt><dd>{row.reorderAt.toFixed(1)}</dd></div>
        <div><dt>Economic order quantity</dt><dd>{row.batch.toFixed(1)}</dd></div>
        <div><dt>Target stock level</dt><dd>{row.target.toFixed(1)}</dd></div>
        <div><dt>Inventory position</dt><dd>{full(row.position, "units")}</dd></div>
      </dl>
    </div>
  );
}

export function Replenishment() {
  const [store, setStore] = useState("CA_1");
  const [category, setCategory] = useState(ALL);
  const [onlyDue, setOnlyDue] = useState(true);
  const [selected, setSelected] = useState("");
  const { rows, error, assumptions, setAssumptions, editStock } = useStock(store);
  const chosen = (rows ?? []).filter((row) => category === ALL || row.category === category);
  const [budget, setBudget] = useState("");
  const limit = budget.trim() === "" || !(Number(budget) >= 0) ? null : Number(budget);
  const needed = chosen.filter((row) => row.quantity > 0);
  const funded = limit === null ? null : withinBudget(needed, limit, assumptions);
  const due = funded ? needed.filter((row) => funded.has(row.item)) : needed;
  const item = chosen.find((row) => row.item === selected);
  const changed = JSON.stringify(assumptions) !== JSON.stringify(defaults);

  const save = () => downloadCsv(
    `demandiq-orders-${store}.csv`,
    ["product", "risk", "on_hand", "on_order", "reorder_point", "safety_stock", "order_quantity", "order_cost_usd", "stock_source"],
    due.map((r) => [r.item, r.level, r.onHand, r.onOrder, r.reorderAt.toFixed(1), r.safety.toFixed(1), r.quantity, r.orderValue.toFixed(2), r.edited ? "entered" : "simulated"]),
    [`DemandIQ replenishment, ${storeName(store)}, as of ${inventoryInfo.asOf}`, `Model version ${forecast.version}`,
      `Assumptions: ${Object.entries(assumptions).map(([k, v]) => `${k}=${v}`).join("; ")}`],
  );

  return (
    <>
      <PageHead title="Replenishment center" action={<button className="secondary" disabled={!rows} onClick={save}>Download CSV</button>}>
        What to order for {storeName(store)} on {formatDate(inventoryInfo.asOf)}
      </PageHead>
      <section className="card spaced-top">
        <div className="card-head">
          <h2>Your assumptions</h2>
          {changed && <button className="secondary" onClick={() => setAssumptions(defaults)}>Reset</button>}
        </div>
        <p className="muted">M5 has no supplier or cost data, so these are assumed until you change them. Results update as you type and stay in this browser.</p>
        <div className="filters form" key={changed ? "edited" : "default"}>
          {fields.map((field) => <NumberField key={field.key} field={field} value={assumptions[field.key]} onCommit={(v) => setAssumptions({ ...assumptions, [field.key]: v })} />)}
        </div>
      </section>
      <div className="filters">
        <StoreSelect value={store} onChange={(v) => { setStore(v); setSelected(""); }} all={false} />
        <CategorySelect value={category} onChange={setCategory} />
        <fieldset>
          <legend>Show</legend>
          <button aria-pressed={onlyDue} onClick={() => setOnlyDue(true)}>To order now</button>
          <button aria-pressed={!onlyDue} onClick={() => setOnlyDue(false)}>All products</button>
        </fieldset>
        <label>Purchasing budget (USD)<input type="number" min={0} step={100} placeholder="No limit" value={budget} onChange={(e) => setBudget(e.target.value)} /></label>
      </div>
      {!rows ? <Loading error={error} /> : (
        <>
          <section className="kpis three-up" aria-label="Order totals">
            <Kpi label="Products to order now" value={full(due.length, "units")} note={funded ? `${full(needed.length - due.length, "units")} more do not fit the budget` : `Of ${full(chosen.length, "units")}`} />
            <Kpi label="Units to order" value={compact(due.reduce((t, r) => t + r.quantity, 0), "units")} note="Reorder point plus one economic order" />
            <Kpi label="Estimated cost" value={compact(due.reduce((t, r) => t + r.orderValue, 0), "revenue")} note="From your assumptions" />
          </section>
          {item && (
            <section className="card spaced" id="product">
              <div className="card-head"><h2>{item.item}</h2><button className="secondary" onClick={() => setSelected("")}>Close</button></div>
              <StockEditor row={item} onSave={(edit) => editStock(item.item, edit)} />
            </section>
          )}
          <section className="card spaced">
            <h2>{onlyDue ? "Products to order now" : "All products"}</h2>
            <p className="muted">{funded && "With a budget, orders that avoid the most stockout cost per dollar come first. "}Stock is simulated unless you enter your own. Select a product to change it.</p>
            <DataTable
              rows={onlyDue ? chosen.filter((r) => due.includes(r) || r.item === selected) : chosen} selected={selected}
              onSelect={(name) => { setSelected(name); requestAnimationFrame(() => document.getElementById("product")?.scrollIntoView({ block: "nearest" })); }}
              sortBy={{ key: "cost", down: true }} empty="Nothing needs ordering."
              columns={[
                { key: "item", label: "Product", render: (r) => r.item, sort: (r) => r.item },
                { key: "level", label: "Risk", render: (r) => <RiskBadge level={r.level} />, sort: (r) => LEVELS.indexOf(r.level) },
                { key: "position", label: "Stock and incoming", number: true, render: (r) => `${full(r.position, "units")}${r.edited ? " (yours)" : ""}`, sort: (r) => r.position },
                { key: "rop", label: "Reorder point", number: true, render: (r) => full(r.reorderAt, "units"), sort: (r) => r.reorderAt },
                { key: "safety", label: "Safety stock", number: true, render: (r) => full(r.safety, "units"), sort: (r) => r.safety },
                { key: "quantity", label: "Order", number: true, render: (r) => <b>{full(r.quantity, "units")}</b>, sort: (r) => r.quantity },
                { key: "cost", label: "Cost", number: true, render: (r) => full(r.orderValue, "revenue"), sort: (r) => r.orderValue },
              ]}
            />
          </section>
        </>
      )}
    </>
  );
}

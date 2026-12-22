"use client";

import Link from "next/link";
import { useState } from "react";
import { CategorySelect, DataTable, Loading, PageHead, RiskBadge, storeName, StoreSelect } from "@/components/ui";
import { LEVELS, type Level } from "@/lib/inventory";
import { inventoryInfo, rules, type StockRow, useStock } from "@/lib/items";
import { ALL, compact, formatDate, full } from "@/lib/overview";

const days = (value: number) => (Number.isFinite(value) ? full(value, "units") : "No demand");

function advice(row: StockRow): string {
  if (row.level === "Critical") {
    const reason = row.onHand <= 0 ? "No stock on hand." : `${full(row.position, "units")} units will not cover the ${full(row.reorderAt - row.safety, "units")} expected before a new order arrives.`;
    return `${reason} ${row.quantity ? `Order ${full(row.quantity, "units")} now.` : "Enough is on order; speed up the delivery."}`;
  }
  if (row.level === "High") return `At or below the reorder point of ${full(row.reorderAt, "units")}. Order ${full(row.quantity, "units")}.`;
  if (row.level === "Medium") return `Reaches its reorder point in about ${Math.ceil(row.daysToReorder)} days. Plan an order.`;
  if (row.signal === "No recent sales") return `No sales in ${row.daysSinceSale} days or more. Check whether to keep it.`;
  if (row.excess > 0) return `${full(row.excess, "units")} units beyond ${rules.overstock_cover_days} days of demand. Pause orders or move stock.`;
  return "No action needed.";
}

const views = [...LEVELS, "Excess stock", "Rising", "Falling", "Slow", "No recent sales"] as const;
type View = (typeof views)[number] | "All";

export function InventoryRisk() {
  const [store, setStore] = useState("CA_1");
  const [category, setCategory] = useState(ALL);
  const [view, setView] = useState<View>("Critical");
  const { rows, error } = useStock(store);
  const chosen = (rows ?? []).filter((row) => category === ALL || row.category === category);
  const matches = (row: StockRow, name: View) =>
    name === "All" || (name === "Excess stock" ? row.excess > 0 : (LEVELS as readonly string[]).includes(name) ? row.level === name : row.signal === name);
  const count = (name: View) => chosen.filter((row) => matches(row, name)).length;
  const stockValue = chosen.reduce((total, row) => total + row.onHand * row.unitCost, 0);
  const excessValue = chosen.reduce((total, row) => total + row.excess * row.unitCost, 0);

  return (
    <>
      <PageHead title="Stock risk">Stock risk in {storeName(store)} on {formatDate(inventoryInfo.asOf)}</PageHead>
      <p className="notice"><strong>Simulated stock.</strong> M5 records sales, not stock. These levels come from running a standard reorder policy on real sales. Enter your own stock in the <Link href="/replenishment">replenishment center</Link>.</p>
      <div className="filters">
        <StoreSelect value={store} onChange={setStore} all={false} />
        <CategorySelect value={category} onChange={setCategory} />
      </div>
      {!rows ? <Loading error={error} /> : (
        <>
          <section className="kpis" aria-label="Stock risk levels">
            {LEVELS.map((level: Level) => (
              <button key={level} className="kpi-button" aria-pressed={view === level} onClick={() => setView(level)}>
                <RiskBadge level={level} /><strong>{full(count(level), "units")}</strong><span className="muted">products</span>
              </button>
            ))}
          </section>
          <p className="note">Stock is worth {compact(stockValue, "revenue")} at assumed cost. {compact(excessValue, "revenue")} of it is beyond {rules.overstock_cover_days} days of demand.</p>
          <section className="card">
            <div className="chips" role="group" aria-label="Show products">
              {(["All", ...views] as View[]).map((name) => (
                <button key={name} aria-pressed={view === name} onClick={() => setView(name)}>{name} <span>{full(count(name), "units")}</span></button>
              ))}
            </div>
            <DataTable
              rows={chosen.filter((row) => matches(row, view))} sortBy={{ key: "revenue", down: true }} empty="No products match."
              columns={[
                { key: "item", label: "Product", render: (r) => r.item, sort: (r) => r.item },
                { key: "level", label: "Risk", render: (r) => <RiskBadge level={r.level} />, sort: (r) => LEVELS.indexOf(r.level) },
                { key: "onHand", label: "On hand", number: true, render: (r) => full(r.onHand, "units"), sort: (r) => r.onHand },
                { key: "onOrder", label: "On order", number: true, render: (r) => full(r.onOrder, "units"), sort: (r) => r.onOrder },
                { key: "cover", label: "Days of cover", number: true, render: (r) => days(r.coverDays), sort: (r) => Math.min(r.coverDays, 1e9) },
                { key: "revenue", label: "Next 30 days", number: true, render: (r) => full(r.expected[2] * r.price, "revenue"), sort: (r) => r.expected[2] * r.price },
                { key: "signal", label: "Demand", render: (r) => r.signal || "Normal", sort: (r) => r.signal },
                { key: "advice", label: "What to do", render: (r) => <span className="wrap">{advice(r)}</span> },
              ]}
            />
          </section>
          <section className="card spaced">
            <h2>How risk is set</h2>
            <dl className="definitions">
              <div><dt>Critical</dt><dd>Nothing on hand, or stock and incoming orders will not cover expected demand before a new order could arrive.</dd></div>
              <div><dt>High</dt><dd>At or below the reorder point.</dd></div>
              <div><dt>Medium</dt><dd>Will reach the reorder point within {rules.reorder_soon_days} days.</dd></div>
              <div><dt>Rising or falling</dt><dd>Last 28 days up 40% or down 30% against the 84 days before, and more than normal variation. Based on real sales.</dd></div>
            </dl>
          </section>
        </>
      )}
    </>
  );
}

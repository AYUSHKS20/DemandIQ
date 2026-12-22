"use client";

import { useState } from "react";
import data from "@/data/simulation.json";
import { PageHead } from "@/components/ui";
import { modelName } from "@/lib/forecast";
import { compact, formatDate, full, percent } from "@/lib/overview";

const NAMES = { traditional: "Traditional", forecast: "Forecast-based", uncertainty: "Uncertainty-aware", cost_aware: "Cost-aware" } as const;
type PolicyId = keyof typeof NAMES;
type Outcome = (typeof data.policies)["traditional"];
const ids = Object.keys(NAMES) as PolicyId[];
const HOW: Record<PolicyId, string> = {
  traditional: "Reorder point and safety stock from average sales over the last 91 days.",
  forecast: "Expected demand from the forecast. Safety stock still uses past variation.",
  uncertainty: "Expected demand from the forecast, and safety stock from its tested 90% range.",
  cost_aware: "As uncertainty-aware, but each product gets the service level that balances stockout and holding cost.",
};
const parts = [["holdingCost", "Holding"], ["orderingCost", "Ordering"], ["stockoutCost", "Stockout"]] as const;
const money = (v: number) => compact(v, "revenue");
const share = (v: number) => `${(v * 100).toFixed(1)}%`;
const results: [string, (o: Outcome) => string][] = [
  ["Total inventory cost", (o) => money(o.totalCost)],
  ["Holding cost", (o) => money(o.holdingCost)],
  ["Overstock part of holding cost", (o) => money(o.overstockCost)],
  ["Ordering cost", (o) => money(o.orderingCost)],
  ["Stockout cost", (o) => money(o.stockoutCost)],
  ["Lost sales", (o) => money(o.lostSales)],
  ["Demand met from stock", (o) => share(o.fillRate)],
  ["Average stock value", (o) => money(o.averageStockValue)],
  ["Stock turns per year", (o) => o.turnover.toFixed(1)],
  ["Revenue", (o) => money(o.revenue)],
  ["Gross profit before inventory cost", (o) => money(o.grossProfit)],
];

export function Financial() {
  const scenarios: Record<string, Record<PolicyId, Outcome>> = { "Base assumptions": data.policies, ...data.sensitivity };
  const [scenario, setScenario] = useState("Base assumptions");
  const outcome = scenarios[scenario];
  const best = ids.reduce((a, b) => (outcome[b].totalCost < outcome[a].totalCost ? b : a));
  const max = Math.max(...ids.map((id) => outcome[id].totalCost));
  const change = outcome[best].totalCost / outcome.traditional.totalCost - 1;
  const a = data.assumptions;

  return (
    <>
      <PageHead title="Policy costs">Four stock policies replayed on real sales, {formatDate(data.from)} to {formatDate(data.to)}</PageHead>
      <p className="notice"><strong>Simulated costs.</strong> Sales and prices are real. Stock, lead times and costs are assumed, so these figures compare policies. They are not savings anyone has achieved.</p>
      <div className="filters">
        <label>Assumptions
          <select value={scenario} onChange={(e) => setScenario(e.target.value)}>{Object.keys(scenarios).map((name) => <option key={name}>{name}</option>)}</select>
        </label>
      </div>
      <section className="card">
        <h2>{best === "traditional" ? "The traditional policy costs least here" : `${NAMES[best]} costs least: ${percent(change)} against traditional`}</h2>
        <ul className="legend">{parts.map(([key, label]) => <li key={key}><i className={`part-${key}`} />{label}</li>)}</ul>
        <ul className="stacks">
          {ids.map((id) => (
            <li key={id}>
              <span>{NAMES[id]}</span>
              <div>{parts.map(([key, label]) => <i key={key} className={`part-${key}`} title={`${label}: ${full(outcome[id][key], "revenue")}`} style={{ width: `${(outcome[id][key] / max) * 100}%` }} />)}</div>
              <b>{money(outcome[id].totalCost)}</b>
            </li>
          ))}
        </ul>
      </section>
      <section className="card spaced">
        <h2>Calculated results</h2>
        <div className="table-wrap"><table>
          <thead><tr><th>Measure</th>{ids.map((id) => <th key={id} className="number">{NAMES[id]}</th>)}</tr></thead>
          <tbody>{results.map(([label, show]) => <tr key={label}><td>{label}</td>{ids.map((id) => <td key={id} className="number">{show(outcome[id])}</td>)}</tr>)}</tbody>
        </table></div>
      </section>
      <section className="card spaced">
        <h2>Does the result hold when assumptions change?</h2>
        <p className="muted">Total cost against the traditional policy under the same assumptions. Negative is cheaper.</p>
        <div className="table-wrap"><table>
          <thead><tr><th>Assumptions</th>{ids.slice(1).map((id) => <th key={id} className="number">{NAMES[id]}</th>)}</tr></thead>
          <tbody>{Object.entries(scenarios).map(([name, o]) => <tr key={name}><td>{name}</td>{ids.slice(1).map((id) => <td key={id} className="number">{percent(o[id].totalCost / o.traditional.totalCost - 1)}</td>)}</tr>)}</tbody>
        </table></div>
      </section>
      <div className="grid two">
        <section className="card">
          <h2>How each policy decides</h2>
          <dl className="definitions">{ids.map((id) => <div key={id}><dt>{NAMES[id]}</dt><dd>{HOW[id]}</dd></div>)}</dl>
        </section>
        <section className="card">
          <h2>Real inputs</h2>
          <dl>
            <div><dt>Products in stores</dt><dd>{full(data.series, "units")}</dd></div>
            <div><dt>Daily sales and prices</dt><dd>M5 dataset</dd></div>
            <div><dt>Forecasts</dt><dd>{modelName(data.forecastModel)}, trained before the period</dd></div>
          </dl>
          <h3>Base assumptions</h3>
          <dl>
            <div><dt>Lead time</dt><dd>{a.lead_time_days} days, give or take {a.lead_time_std}</dd></div>
            <div><dt>Target service level</dt><dd>{share(a.service_level)}</dd></div>
            <div><dt>Cost per order</dt><dd>${a.order_cost.toFixed(2)}</dd></div>
            <div><dt>Product cost</dt><dd>{share(a.unit_cost_share)} of price</dd></div>
            <div><dt>Yearly holding cost</dt><dd>{share(a.holding_rate)} of product cost</dd></div>
            <div><dt>Extra cost per lost sale</dt><dd>{share(a.stockout_penalty_share)} of price</dd></div>
          </dl>
        </section>
      </div>
    </>
  );
}

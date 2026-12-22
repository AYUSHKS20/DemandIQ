"use client";

import { useState } from "react";
import { Bars, Columns } from "@/components/Bars";
import { TrendChart } from "@/components/TrendChart";
import {
  ALL, categories, categoryName, compact, formatDate, full, type Metric, overview, percent,
  periodTotal, topProducts, weekdayAverages, weeklyTotals,
} from "@/lib/overview";

const totalWeeks = overview.weeks.length;
const periods = [
  { weeks: 13, label: "Last 13 weeks" },
  { weeks: 52, label: "Last 52 weeks" },
  { weeks: 104, label: "Last 2 years" },
  { weeks: totalWeeks, label: "All data" },
];
const weekdays = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

function Change({ value }: { value: number | null }) {
  if (value === null) return <span className="muted">No earlier period</span>;
  const direction = Math.abs(value) < 0.0005 ? "flat" : value > 0 ? "up" : "down";
  return (
    <span className={`change ${direction}`}>
      <span aria-hidden="true">{{ up: "▲", down: "▼", flat: "●" }[direction]}</span> {percent(value)}
    </span>
  );
}

function toggleTheme() {
  const root = document.documentElement;
  const next = root.dataset.theme === "dark" ? "light" : "dark";
  root.dataset.theme = next;
  try {
    localStorage.setItem("theme", next);
  } catch {
    // Storage can be blocked; the theme then lasts for this visit only.
  }
}

export function Overview() {
  const [store, setStore] = useState(ALL);
  const [category, setCategory] = useState(ALL);
  const [weeks, setWeeks] = useState(52);
  const [metric, setMetric] = useState<Metric>("revenue");
  const [asTable, setAsTable] = useState(false);

  const revenue = weeklyTotals(store, category, "revenue");
  const units = weeklyTotals(store, category, "units");
  const revenueTotal = periodTotal(revenue, weeks);
  const unitsTotal = periodTotal(units, weeks);
  const price = revenueTotal.current / unitsTotal.current;
  const priceBefore =
    revenueTotal.previous && unitsTotal.previous ? revenueTotal.previous / unitsTotal.previous : null;
  const productCount = Object.entries(overview.productsByCategory)
    .filter(([id]) => category === ALL || id === category)
    .reduce((total, [, count]) => total + count, 0);

  const series = (metric === "revenue" ? revenue : units).slice(-weeks);
  const shownWeeks = overview.weeks.slice(-weeks);
  const bar = (label: string, value: number) => ({
    label, value, display: compact(value, metric), detail: `${label}: ${full(value, metric)}`,
  });
  const storeRows = overview.stores
    .map((id) => bar(id.replace("_", " "), periodTotal(weeklyTotals(id, category, metric), weeks).current))
    .sort((a, b) => b.value - a.value);
  const categoryRows = categories
    .map((id) => bar(categoryName(id), periodTotal(weeklyTotals(store, id, metric), weeks).current))
    .sort((a, b) => b.value - a.value);
  const weekdayRows = weekdayAverages(store, category).map((value, i) => ({
    label: weekdays[i], value, display: compact(value, "units"),
    detail: `${weekdays[i]}: ${full(value, "units")} units on average`,
  }));
  const metricName = metric === "revenue" ? "Revenue" : "Units sold";

  return (
    <>
      <header>
        <div>
          <h1>Overview</h1>
          <p>Walmart sales, {formatDate(shownWeeks[0])} to {formatDate(overview.lastDay)}</p>
        </div>
        <button className="secondary" onClick={toggleTheme}>Switch theme</button>
      </header>

      <div className="filters">
        <label>Store
          <select value={store} onChange={(event) => setStore(event.target.value)}>
            <option value={ALL}>All stores</option>
            {overview.stores.map((id) => <option key={id} value={id}>{id.replace("_", " ")}</option>)}
          </select>
        </label>
        <label>Category
          <select value={category} onChange={(event) => setCategory(event.target.value)}>
            <option value={ALL}>All categories</option>
            {categories.map((id) => <option key={id} value={id}>{categoryName(id)}</option>)}
          </select>
        </label>
        <label>Period
          <select value={weeks} onChange={(event) => setWeeks(Number(event.target.value))}>
            {periods.map((period) => <option key={period.weeks} value={period.weeks}>{period.label}</option>)}
          </select>
        </label>
        <fieldset>
          <legend>Charts show</legend>
          {(["revenue", "units"] as const).map((option) => (
            <button key={option} aria-pressed={metric === option} onClick={() => setMetric(option)}>
              {option === "revenue" ? "Revenue" : "Units"}
            </button>
          ))}
        </fieldset>
      </div>

      <section className="kpis" aria-label="Key figures">
        <article><h2>Revenue</h2><strong>{compact(revenueTotal.current, "revenue")}</strong><Change value={revenueTotal.change} /></article>
        <article><h2>Units sold</h2><strong>{compact(unitsTotal.current, "units")}</strong><Change value={unitsTotal.change} /></article>
        <article><h2>Average price per unit</h2><strong>${price.toFixed(2)}</strong><Change value={priceBefore ? price / priceBefore - 1 : null} /></article>
        <article><h2>Products</h2><strong>{full(productCount, "units")}</strong><span className="muted">In {store === ALL ? `${overview.stores.length} stores` : store.replace("_", " ")}</span></article>
      </section>
      <p className="note">Changes compare with the same number of weeks immediately before.</p>

      <section className="card">
        <div className="card-head">
          <h2>{metricName} by week</h2>
          <button className="secondary" onClick={() => setAsTable(!asTable)}>{asTable ? "Show chart" : "Show table"}</button>
        </div>
        {asTable ? (
          <div className="scroll" tabIndex={0} role="region" aria-label={`${metricName} by week`}>
            <table>
              <thead><tr><th>Week of</th><th className="number">{metricName}</th></tr></thead>
              <tbody>
                {shownWeeks.map((week, i) => (
                  <tr key={week}><td>{formatDate(week)}</td><td className="number">{full(series[i], metric)}</td></tr>
                )).reverse()}
              </tbody>
            </table>
          </div>
        ) : (
          <TrendChart weeks={shownWeeks} values={series} metric={metric} />
        )}
      </section>

      <div className="grid three">
        <section className="card"><h2>{metricName} by store</h2><Bars rows={storeRows} /></section>
        <section className="card"><h2>{metricName} by category</h2><Bars rows={categoryRows} /></section>
        <section className="card">
          <h2>Average units by day</h2>
          <p className="muted">Last {overview.recentWeeks} weeks</p>
          <Columns rows={weekdayRows} />
        </section>
      </div>

      <div className="grid two">
        <section className="card">
          <h2>Top products by revenue</h2>
          <p className="muted">Last {overview.recentWeeks} weeks against the {overview.recentWeeks} before. M5 hides real product names.</p>
          <div className="table-wrap">
            <table>
              <thead><tr><th>Product</th><th className="number">Revenue</th><th className="number">Units</th><th className="number">Change</th></tr></thead>
              <tbody>
                {topProducts(store, category).map((row) => (
                  <tr key={row.item}>
                    <td>{row.item}</td>
                    <td className="number">{full(row.revenue, "revenue")}</td>
                    <td className="number">{full(row.units, "units")}</td>
                    <td className="number">{row.previousRevenue ? <Change value={row.revenue / row.previousRevenue - 1} /> : <span className="muted">No earlier sales</span>}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
        <section className="card">
          <h2>Forecasts and inventory risk</h2>
          <p>No model has been trained yet, so there are no predictions to show. Forecasts will appear here once models have been tested against past sales.</p>
          <p>M5 does not record stock levels. Inventory results will be simulations and labelled that way.</p>
          <h3>Data checks</h3>
          <dl>
            <div><dt>Daily rows checked</dt><dd>{full(overview.quality.rows, "units")}</dd></div>
            <div><dt>Duplicate rows removed</dt><dd>{overview.quality.duplicatesRemoved}</dd></div>
            <div><dt>Days with zero sales</dt><dd>{(overview.quality.zeroSalesShare * 100).toFixed(1)}%</dd></div>
          </dl>
        </section>
      </div>
    </>
  );
}

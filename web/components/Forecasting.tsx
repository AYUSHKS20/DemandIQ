"use client";

import { useState } from "react";
import { ForecastChart } from "@/components/ForecastChart";
import { CategorySelect, DataTable, Kpi, Loading, PageHead, storeName, StoreSelect } from "@/components/ui";
import { forecast, groupPoints, HORIZONS, itemPoints, modelName, sum } from "@/lib/forecast";
import { downloadCsv, useItems } from "@/lib/items";
import { ALL, categoryName, compact, formatDate, full, percent } from "@/lib/overview";

export function Forecasting() {
  const [store, setStore] = useState(ALL);
  const [category, setCategory] = useState(ALL);
  const [horizon, setHorizon] = useState(30);
  const [selected, setSelected] = useState("");
  const { items, error } = useItems(store);
  const h = HORIZONS.indexOf(horizon);

  const group = forecast.groups[store][category];
  const expected = sum(group.expected.slice(0, horizon));
  const before = sum(group.history.slice(-horizon));
  const rows = (items ?? []).filter((item) => category === ALL || item.category === category);
  const revenue = rows.reduce((total, item) => total + item.expected[h] * item.price, 0);
  const item = rows.find((row) => row.item === selected);

  const save = () => downloadCsv(
    `demandiq-forecast-${store}-${horizon}d.csv`,
    ["product", "expected_units", "p50", "p80", "p90", "low_90", "high_90", "current_price_usd"],
    rows.map((row) => [row.item, row.expected[h], row.p50[h], row.p80[h], row.p90[h], row.lower[h], row.upper[h], row.price]),
    [`DemandIQ forecast, ${storeName(store)}, next ${horizon} days after ${forecast.trainedThrough}`,
      `Model version ${forecast.version}`, "The 90% range is a likely range, not a guaranteed limit"],
  );

  return (
    <>
      <PageHead title="Demand forecasting" action={<button className="secondary" disabled={!items} onClick={save}>Download CSV</button>}>
        {modelName(forecast.model)} forecast from {formatDate(forecast.trainedThrough)}, the last day in the dataset
      </PageHead>
      <div className="filters">
        <StoreSelect value={store} onChange={setStore} />
        <CategorySelect value={category} onChange={setCategory} />
        <fieldset>
          <legend>Days ahead</legend>
          {HORIZONS.map((days) => <button key={days} aria-pressed={days === horizon} onClick={() => setHorizon(days)}>{days}</button>)}
        </fieldset>
      </div>
      <section className="kpis three-up" aria-label="Forecast totals">
        <Kpi label={`Expected units, next ${horizon} days`} value={compact(expected, "units")} note={`${percent(expected / before - 1)} against the last ${horizon} days`} />
        <Kpi label="Expected revenue" value={items ? compact(revenue, "revenue") : "…"} note="At current prices" />
        <Kpi label="Products forecast" value={items ? full(rows.length, "units") : "…"} note={store === ALL ? "In all stores" : `In ${storeName(store)}`} />
      </section>
      <section className="card spaced">
        <h2>Daily demand, {category === ALL ? "all categories" : categoryName(category)}, {storeName(store)}</h2>
        <ForecastChart points={groupPoints(store, category, horizon)} unit="day" />
        <p className="muted">The shaded range aims to hold 90% of days. In the final test it held 94% to 97%. Demand can still fall outside it.</p>
      </section>
      {item && (
        <section className="card spaced" id="product">
          <div className="card-head">
            <h2>Weekly demand for {item.item}, {storeName(store)}</h2>
            <button className="secondary" onClick={() => setSelected("")}>Close</button>
          </div>
          <ForecastChart points={itemPoints(item)} unit="week" />
        </section>
      )}
      <section className="card spaced">
        <h2>Products</h2>
        <p className="muted">Total units over the next {horizon} days. P80 means demand should stay at or below this level 80% of the time. Select a product to see its weekly forecast.</p>
        {items ? (
          <DataTable
            rows={rows} selected={selected} empty="No products match."
            onSelect={(name) => { setSelected(name); requestAnimationFrame(() => document.getElementById("product")?.scrollIntoView({ block: "nearest" })); }}
            sortBy={{ key: "expected", down: true }}
            columns={[
              { key: "item", label: "Product", render: (r) => r.item, sort: (r) => r.item },
              { key: "expected", label: "Expected", number: true, render: (r) => full(r.expected[h], "units"), sort: (r) => r.expected[h] },
              { key: "p50", label: "P50", number: true, render: (r) => full(r.p50[h], "units"), sort: (r) => r.p50[h] },
              { key: "p80", label: "P80", number: true, render: (r) => full(r.p80[h], "units"), sort: (r) => r.p80[h] },
              { key: "p90", label: "P90", number: true, render: (r) => full(r.p90[h], "units"), sort: (r) => r.p90[h] },
              { key: "range", label: "90% range", number: true, render: (r) => `${full(r.lower[h], "units")} to ${full(r.upper[h], "units")}` },
              { key: "last", label: "Last 28 days", number: true, render: (r) => full(r.last28, "units"), sort: (r) => r.last28 },
              { key: "price", label: "Price", number: true, render: (r) => `$${r.price.toFixed(2)}`, sort: (r) => r.price },
            ]}
          />
        ) : <Loading error={error} />}
      </section>
    </>
  );
}

"use client";

import { useState } from "react";
import raw from "@/data/models.json";
import { PageHead } from "@/components/ui";
import { forecast, HORIZONS, modelName } from "@/lib/forecast";
import { downloadCsv } from "@/lib/items";
import { formatDate, full } from "@/lib/overview";

type Score = { mae: number; rmse: number; wape: number | null; mase: number | null; rmsse: number | null; bias: number | null };
type Scores = Record<string, Record<string, Score>>;
type Coverage = { start: number; end: number; uncalibrated: number; coverage: number; below: Record<string, number>; pinball: number; baselinePinball: number; averageWidth: number; byVolume: number[] };
const data = raw as unknown as {
  winner: string; folds: { role: string; trainedThrough: string; forecastThrough: string }[];
  allSeries: { series: number; validation: Scores; test: Scores }; panel: { series: number; validation: Scores; test: Scores };
  timing: Record<string, { train_seconds: number; predict_seconds: number }>;
  testWapeByLevel: Record<string, Record<string, number>>; intervals: { itemStore: Coverage[]; product: Coverage[] };
};
const pct = (v: number | null) => (v === null ? "Not defined" : `${(v * 100).toFixed(1)}%`);
const num = (v: number | null) => (v === null ? "Not defined" : v.toFixed(3));
const LEVEL: Record<string, string> = { total: "All stores together", category: "Category", store: "Store", store_category: "Category in a store" };

function Comparison({ scores, winner }: { scores: Record<string, Score>; winner: string }) {
  const rows = Object.entries(scores).sort((a, b) => (a[1].rmsse ?? 9) - (b[1].rmsse ?? 9));
  return (
    <div className="table-wrap"><table>
      <thead><tr><th>Model</th>{["RMSSE", "MASE", "WAPE", "MAE", "RMSE", "Bias", "Training", "Predicting"].map((h) => <th key={h} className="number">{h}</th>)}</tr></thead>
      <tbody>{rows.map(([id, s]) => {
        const t = data.timing[id];
        const sample = id === "arima" || id === "sarima";
        return (
          <tr key={id} className={id === winner ? "selected" : ""}>
            <td>{modelName(id)}{id === winner && <span className="tag">In use</span>}</td>
            <td className="number">{num(s.rmsse)}</td><td className="number">{num(s.mase)}</td><td className="number">{pct(s.wape)}</td>
            <td className="number">{num(s.mae)}</td><td className="number">{num(s.rmse)}</td><td className="number">{pct(s.bias)}</td>
            <td className="number">{t.train_seconds.toFixed(0)} s</td><td className="number">{sample ? "Included" : `${t.predict_seconds.toFixed(1)} s`}</td>
          </tr>
        );
      })}</tbody>
    </table></div>
  );
}

export function ModelLab() {
  const [part, setPart] = useState<"test" | "validation">("test");
  const [horizon, setHorizon] = useState(60);
  const at = (scores: Scores) => Object.fromEntries(Object.entries(scores).map(([id, s]) => [id, s[horizon]]));
  const test = data.folds.find((f) => f.role === "test")!;
  const save = () => downloadCsv("demandiq-models.csv",
    ["products_tested", "period", "days_ahead", "model", "rmsse", "mase", "wape", "mae", "rmse", "bias"],
    (["allSeries", "panel"] as const).flatMap((set) => (["validation", "test"] as const).flatMap((p) =>
      Object.entries(data[set][p]).flatMap(([id, byHorizon]) => HORIZONS.map((h) => {
        const s = byHorizon[h];
        return [set === "panel" ? "sample" : "all", p, h, modelName(id), ...[s.rmsse, s.mase, s.wape, s.mae, s.rmse, s.bias].map((v) => v?.toFixed(5) ?? "")];
      })))),
    [`DemandIQ model comparison, version ${forecast.version}`, `Test period ends ${test.forecastThrough}`]);
  return (
    <>
      <PageHead title="Model laboratory" action={<button className="secondary" onClick={save}>Download CSV</button>}>
        Every model forecast past periods it had never seen
      </PageHead>
      <div className="filters">
        <fieldset><legend>Period</legend>
          <button aria-pressed={part === "test"} onClick={() => setPart("test")}>Final test</button>
          <button aria-pressed={part === "validation"} onClick={() => setPart("validation")}>Validation</button>
        </fieldset>
        <fieldset><legend>Days ahead</legend>
          {HORIZONS.map((h) => <button key={h} aria-pressed={h === horizon} onClick={() => setHorizon(h)}>{h}</button>)}
        </fieldset>
      </div>
      <section className="card">
        <h2>All {full(data.allSeries.series, "units")} products in stores</h2>
        <p className="muted">Daily errors over the first {horizon} days, best RMSSE first. Lower is better; bias is best near zero.</p>
        <Comparison scores={at(data.allSeries[part])} winner={data.winner} />
      </section>
      <section className="card spaced">
        <h2>Same sample of {data.panel.series} products, with ARIMA and SARIMA</h2>
        <p className="muted">These two need a separate fit per product, which is too slow for every product, so all models are compared on one random sample.</p>
        <Comparison scores={at(data.panel[part])} winner={data.winner} />
      </section>
      <div className="grid two">
        <section className="card">
          <h2>Did the 90% ranges hold?</h2>
          <p className="muted">Share of real outcomes inside the range in the final test. Ranges were adjusted on earlier periods only.</p>
          <div className="table-wrap"><table>
            <thead><tr><th>Days ahead</th><th className="number">Before adjusting</th><th className="number">One store</th><th className="number">All stores</th></tr></thead>
            <tbody>{data.intervals.itemStore.map((row, i) => row.start === 1 && (
              <tr key={row.end}><td>1 to {row.end}</td><td className="number">{pct(row.uncalibrated)}</td><td className="number">{pct(row.coverage)}</td><td className="number">{pct(data.intervals.product[i].coverage)}</td></tr>
            ))}</tbody>
          </table></div>
        </section>
        <section className="card">
          <h2>Daily error by level</h2>
          <p className="muted">WAPE in the final test, 60 days ahead. Single products are hard to predict; totals are much steadier.</p>
          <div className="table-wrap"><table>
            <thead><tr><th>Level</th><th className="number">{modelName(data.winner)}</th><th className="number">Moving average</th></tr></thead>
            <tbody>{Object.keys(LEVEL).map((level) => <tr key={level}><td>{LEVEL[level]}</td><td className="number">{pct(data.testWapeByLevel[data.winner][level])}</td><td className="number">{pct(data.testWapeByLevel.moving_average[level])}</td></tr>)}</tbody>
          </table></div>
        </section>
      </div>
      <section className="card spaced">
        <h2>Are P50, P80 and P90 honest?</h2>
        <p className="muted">Share of real totals at or below each level in the final test, for one product in one store. A share below the target means demand came in higher than the forecast expected. The quantile score is an average error; lower is better.</p>
        <div className="table-wrap"><table>
          <thead><tr><th>Days ahead</th>{["P50", "P80", "P90", "P95", "Quantile score", "Score from past average"].map((h) => <th key={h} className="number">{h}</th>)}</tr></thead>
          <tbody>{data.intervals.itemStore.filter((r) => r.start === 1).map((r) => (
            <tr key={r.end}><td>1 to {r.end}</td>{["0.5", "0.8", "0.9", "0.95"].map((q) => <td key={q} className="number">{pct(r.below[q])}</td>)}<td className="number">{num(r.pinball)}</td><td className="number">{num(r.baselinePinball)}</td></tr>
          ))}</tbody>
        </table></div>
      </section>
      <section className="card spaced">
        <h2>Do ranges hold for slow and fast sellers?</h2>
        <p className="muted">Share of real totals inside the 90% range in the final test, for one product in one store, grouped by average daily sales.</p>
        <div className="table-wrap"><table>
          <thead><tr><th>Days ahead</th>{["Under 0.3 a day", "0.3 to 1", "1 to 3", "3 or more"].map((h) => <th key={h} className="number">{h}</th>)}</tr></thead>
          <tbody>{data.intervals.itemStore.filter((r) => r.start === 1).map((r) => <tr key={r.end}><td>1 to {r.end}</td>{r.byVolume.map((v, i) => <td key={i} className="number">{pct(v)}</td>)}</tr>)}</tbody>
        </table></div>
      </section>
      <section className="card spaced">
        <h2>How the model was chosen</h2>
        <p>{modelName(data.winner)} had the lowest average RMSSE across three validation periods. The final test, {formatDate(test.trainedThrough)} to {formatDate(test.forecastThrough)}, played no part in the choice. RMSSE compares errors with a simple forecast of each product; it suits products that sell on few days, where percentage errors mislead.</p>
        <div className="table-wrap"><table>
          <thead><tr><th>Period</th><th>Trained on sales to</th><th>Forecast to</th></tr></thead>
          <tbody>{data.folds.map((f) => <tr key={f.trainedThrough}><td>{f.role === "test" ? "Final test" : "Validation"}</td><td>{formatDate(f.trainedThrough)}</td><td>{formatDate(f.forecastThrough)}</td></tr>)}</tbody>
        </table></div>
      </section>
    </>
  );
}

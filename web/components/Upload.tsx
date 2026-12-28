"use client";

import { type ReactNode, useState } from "react";
import { ForecastChart, type ForecastPoint } from "@/components/ForecastChart";
import { Kpi, PageHead } from "@/components/ui";
import { addDays, sum } from "@/lib/forecast";
import { downloadCsv } from "@/lib/items";
import { formatDate, full } from "@/lib/overview";
import { checkSales, type Report, weekdayForecast, weekdayTest } from "@/lib/upload";

const LIMIT_MB = 50;

export function Upload({ notice }: { notice?: ReactNode }) {
  const [report, setReport] = useState<Report | null>(null);
  const [name, setName] = useState("");
  const [error, setError] = useState("");

  const read = async (file: File | undefined) => {
    if (!file) return;
    setReport(null); setError(""); setName(file.name);
    try {
      if (file.size > LIMIT_MB * 1e6) throw new Error(`The file is larger than ${LIMIT_MB} MB. Try a shorter period.`);
      setReport(checkSales(await file.text()));
    } catch (problem) {
      setError((problem as Error).message);
    }
  };
  const sample = () => downloadCsv("demandiq-sample.csv", ["date", "product", "store", "units", "price"],
    Array.from({ length: 70 }, (_, i) => [addDays("2026-01-05", i), "EXAMPLE-1", "STORE-1", [12, 10, 11, 13, 18, 25, 21][i % 7] + (i % 3), 4.5]), []);

  const units = report?.daily.map((day) => day.units) ?? [];
  const enough = units.filter((value) => value !== null).length >= 28;
  const next = enough ? weekdayForecast(units, 30) : [];
  const total = (days: number) => full(sum(next.slice(0, days).map((value) => value ?? 0)), "units");
  const wape = weekdayTest(units);
  const points: ForecastPoint[] = report && enough ? [
    ...report.daily.slice(-90).map((day) => ({ date: day.date, actual: day.units })),
    ...next.map((expected, i) => ({ date: addDays(report.to, i + 1), expected })),
  ] : [];

  return (
    <>
      <PageHead title="Check your data">See whether your sales history is ready for forecasting</PageHead>
      {notice}
      <section className="card spaced-top">
        <h2>Choose a CSV file</h2>
        <p>Use one row per day, product and store, with columns <code>date</code>, <code>product</code>, <code>store</code> and <code>units</code>. <code>price</code> is optional. Write dates as 2026-01-31.</p>
        <p className="muted">Your file is read in this browser and never uploaded to a server.</p>
        <div className="filters">
          <label>Sales file<input type="file" accept=".csv,text/csv" onChange={(e) => { void read(e.target.files?.[0]); e.target.value = ""; }} /></label>
          <button className="secondary" onClick={sample}>Download an example</button>
        </div>
        {error && <p className="error" role="alert">{name}: {error}</p>}
      </section>
      {report && (
        <>
          <section className="kpis spaced" aria-label="File summary">
            <Kpi label="Usable rows" value={full(report.valid, "units")} note={`Of ${full(report.rows, "units")} in ${name}`} />
            <Kpi label="Products" value={full(report.products, "units")} note={`In ${full(report.stores, "units")} ${report.stores === 1 ? "store" : "stores"}`} />
            <Kpi label="Days covered" value={full(units.length, "units")} note={`${formatDate(report.from)} to ${formatDate(report.to)}`} />
            <Kpi label="Rows with problems" value={full(report.problems.reduce((t, p) => t + p.rows, 0), "units")} note={`${full(report.duplicates, "units")} exact duplicates ignored`} />
          </section>
          <section className="card spaced">
            <h2>{report.problems.length || report.missingDays ? "What to fix" : "No problems found"}</h2>
            {report.problems.length > 0 && <div className="table-wrap"><table>
              <thead><tr><th>Problem</th><th className="number">Rows left out</th><th>First example</th></tr></thead>
              <tbody>{report.problems.map((p) => <tr key={p.message}><td className="wrap">{p.message}</td><td className="number">{full(p.rows, "units")}</td><td>{p.example}</td></tr>)}</tbody>
            </table></div>}
            {report.missingDays > 0 && <p>{full(report.missingDays, "units")} days have no rows. They are treated as unknown, not as zero sales. Add them with 0 units if stores were open and sold nothing.</p>}
            <p className="muted">{units.length >= 364 ? "At least a year of history, enough for the full models." : "The full models need at least 364 days of history to learn the seasons."}</p>
          </section>
          {enough ? (
            <section className="card spaced">
              <h2>Simple starting forecast, all products together</h2>
              <ForecastChart points={points} unit="day" />
              <p>Next 7 days: {total(7)} units. Next 14: {total(14)}. Next 30: {total(30)}.{next.includes(null) && " Weekdays without any record are left out."}</p>
              <p className="muted">This averages the last four recorded sales on the same weekday. It is not the trained DemandIQ model. {wape === null ? "It needs at least 56 days, with most of the last 28 recorded, to be tested." : `Tested on your last 28 days, its error (WAPE) was ${(wape * 100).toFixed(1)}%.`}</p>
            </section>
          ) : <p className="card spaced">Add at least 28 days with sales records to see a starting forecast.</p>}
        </>
      )}
    </>
  );
}

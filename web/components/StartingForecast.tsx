import { ForecastChart, type ForecastPoint } from "@/components/ForecastChart";
import { addDays, sum } from "@/lib/forecast";
import { full } from "@/lib/overview";
import { weekdayForecast, weekdayTest } from "@/lib/upload";
import type { Starting } from "@/lib/workspace";

/** A simple weekday average, so that a saved file shows something useful before a model is trained. */
export function StartingForecast({ to, units }: Starting) {
  if (units.filter((value) => value !== null).length < 28) return <p className="card spaced">Add at least 28 days with sales records to see a starting forecast.</p>;
  const next = weekdayForecast(units, 30), wape = weekdayTest(units), past = units.slice(-90);
  const total = (days: number) => full(sum(next.slice(0, days).map((value) => value ?? 0)), "units");
  const points: ForecastPoint[] = [
    ...past.map((actual, i) => ({ date: addDays(to, i + 1 - past.length), actual })),
    ...next.map((expected, i) => ({ date: addDays(to, i + 1), expected })),
  ];
  return (
    <section className="card spaced">
      <h2>Simple starting forecast, all products together</h2>
      <ForecastChart points={points} unit="day" />
      <p>Next 7 days: {total(7)} units. Next 14: {total(14)}. Next 30: {total(30)}.{next.includes(null) && " Weekdays without any record are left out."}</p>
      <p className="muted">This averages the last four recorded sales on the same weekday. It is not the trained DemandIQ model. {wape === null ? "It needs at least 56 days, with most of the last 28 recorded, to be tested." : `Tested on your last 28 days, its error (WAPE) was ${(wape * 100).toFixed(1)}%.`}</p>
    </section>
  );
}

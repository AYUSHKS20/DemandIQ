/** A simple starting forecast for a sales file, made in the browser. */

/**
 * Average of the last four recorded sales on the same weekday: a simple starting point, not the
 * trained model. Days without a record are skipped. A weekday that was never recorded stays null.
 */
export function weekdayForecast(units: (number | null)[], days: number): (number | null)[] {
  const byWeekday = Array.from({ length: 7 }, (_, i) => {
    const recent: number[] = [];
    for (let day = units.length - 7 + i; day >= 0 && recent.length < 4; day -= 7) {
      const value = units[day];
      if (value !== null && value !== undefined) recent.push(value);
    }
    return recent.length ? recent.reduce((a, b) => a + b, 0) / recent.length : null;
  });
  return Array.from({ length: days }, (_, i) => byWeekday[i % 7]);
}

/** Error on the recorded days of the last 28, when forecast from the days before them. */
export function weekdayTest(units: (number | null)[]): number | null {
  if (units.length < 56) return null;
  const guess = weekdayForecast(units.slice(0, -28), 28);
  let error = 0, total = 0, days = 0;
  units.slice(-28).forEach((actual, i) => {
    const expected = guess[i];
    if (actual === null || expected === null) return;
    error += Math.abs(actual - expected); total += actual; days++;
  });
  return days >= 14 && total > 0 ? error / total : null;
}

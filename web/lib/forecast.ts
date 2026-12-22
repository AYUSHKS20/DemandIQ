import forecastData from "@/data/forecast.json";
import type { ForecastPoint } from "@/components/ForecastChart";
import type { Item } from "@/lib/items";

type Group = { history: number[]; expected: number[]; lower: number[]; upper: number[] };
export const forecast = forecastData as Omit<typeof forecastData, "groups"> & {
  groups: Record<string, Record<string, Group>>;
};
export const HORIZONS = [7, 14, 30, 60];
const MODEL_NAMES: Record<string, string> = {
  moving_average: "Moving average", exponential_smoothing: "Exponential smoothing", arima: "ARIMA",
  sarima: "SARIMA", lightgbm: "LightGBM", xgboost: "XGBoost", lstm: "LSTM", ensemble: "Ensemble",
};
export const modelName = (id: string) => MODEL_NAMES[id] ?? id;

export function addDays(iso: string, days: number): string {
  const date = new Date(`${iso}T00:00:00Z`);
  date.setUTCDate(date.getUTCDate() + days);
  return date.toISOString().slice(0, 10);
}
export const sum = (values: number[]) => values.reduce((total, value) => total + value, 0);

export function groupPoints(store: string, category: string, horizon: number): ForecastPoint[] {
  const group = forecast.groups[store][category];
  const shown = Math.max(horizon, 28) * 2;
  const history = group.history.slice(-shown);
  return [
    ...history.map((actual, i) => ({ date: addDays(forecast.trainedThrough, i + 1 - history.length), actual })),
    ...group.expected.slice(0, horizon).map((expected, i) => ({
      date: addDays(forecast.trainedThrough, i + 1), expected, lower: group.lower[i], upper: group.upper[i],
    })),
  ];
}

export function itemPoints(item: Item): ForecastPoint[] {
  const weeks = item.history.length;
  return [
    ...item.history.map((actual, i) => ({ date: addDays(forecast.trainedThrough, 1 - 7 * (weeks - i)), actual })),
    ...item.weekExpected.map((expected, i) => ({
      date: addDays(forecast.trainedThrough, 1 + 7 * i), expected, lower: item.weekLower[i], upper: item.weekUpper[i],
    })),
  ];
}

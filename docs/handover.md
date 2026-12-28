# Handover

Written 2026-12-22 so that work can resume without the original chat. To resume, open this
repository and read this file, then the [README](../README.md),
[roadmap](roadmap.md) and the owner's full [project plan](project_plan.md).

## Goal

A Data Science internship portfolio project: an AI-powered inventory decision platform with
three core ideas, demand, inventory and financial intelligence. It is a separate project
with its own repository and shares nothing with any other project.

## Where things are

- Live site: https://demand-iq-theta.vercel.app, Vercel project `demand-iq`, root directory `web`.
- Vercel publishes `main`. Work on a branch; pushing to `main` updates the live site.
- Raw data, processed data and trained models are not in Git. The README commands recreate them.
- Python 3.11. Keep the clone in a short path, because SHAP's dependency Numba fails in long ones.

## Status

Modules A to G are built: overview, forecasting, product analytics, model laboratory, stock
risk, replenishment and policy costs, plus the data workspace. Modules H to N are not:
scenario simulator, supplier intelligence, anomaly detection, explanations (SHAP),
monitoring and assistant.

Results are in the [README](../README.md#results). LightGBM was chosen, and the cost-aware
policy was cheapest in every simulated case.

Open items inside modules A to G: a product filter and demand distribution chart on the
overview, PDF reports, a written data exploration, and separate Store Analytics and Settings
pages. Store and category filters exist on the other pages.

Since 2026-12-28 work follows the owner's 18-module blueprint; its state and build order are in
the [blueprint checklist](blueprint_checklist.md). `src/workspace` reads, cleans and saves a
business's own sales file in versions. `api` offers it to the data workspace page on this PC. The
live site is built without an API address, so there `web/lib/browser` applies the same rules and
saves in the visitor's browser. Change the rules in both places; tests compare them. All of this is
separate from the M5 pipeline and does not feed the models yet. Models must load such data through `Store.training_sales`, which refuses data that
failed an essential check.

## How evaluation works

- Forecasts are direct: every sales feature looks back from the forecast origin, and tests
  tamper with future sales to prove nothing leaks. Only calendar and price use the target day.
- Folds start 240, 180, 150, 120 and 60 days before the last sale. 240 is for tuning and
  simulation calibration, 180 to 120 choose the model, and 60 is the final test.
- The model is chosen by RMSSE, because MAE and WAPE reward forecasting too low when most days
  are zero. ARIMA and SARIMA run on a 200-series sample only, as they are fitted one by one.
- Ranges are LightGBM quantile models trained on demand relative to each product's own
  average, then calibrated on past errors by sales volume. An earlier version without that
  scaling gave far too wide ranges for the fastest sellers.
- The ensemble is a plain average of LightGBM, XGBoost and LSTM.

## Known limits

- M5 has no stock, supplier or cost data. Stock levels and costs are simulated from the
  assumptions in `configs/inventory.yaml`. They are not savings anyone achieved.
- The range method was corrected after its first test results had been seen, so coverage on the
  final test is not fully independent. P80 runs slightly low.
- Fixed daily range bands for store totals are learned from few past periods.
- Product totals over all stores use their own calibration.
- The simulation reviews stock with lost sales, and lead times are assumed, not observed.
- The data workspace gives a simple weekday average. It does not run the trained models on
  uploaded files.

## Standing rules

- Never show invented metrics. Label simulated and assumed values where they appear.
- Do not claim stockouts happened in M5, or present feature importance as cause.
- Keep raw data, secrets and trained models out of Git.
- Explain a milestone before building it, test it, update the README, commit clearly.
- Ask before updating `main`, since that publishes the site.

## Design

Dark navy and white with one violet accent, rounded cards, and green, amber and red only for
status, always with an icon and label. Charts have a legend, tooltip or table.

## Next

1. Explain forecasts and recommendations with SHAP (run from a short path).
2. Scenario simulator: promotion, price, lead time and demand changes.
3. Lead-time risk and forecasts for new products.
4. FastAPI and PostgreSQL, then accounts, Docker and CI. Vercel can host the site, but the
   API and database need their own hosting choice.

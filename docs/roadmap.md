# Roadmap

DemandIQ is a decision platform, not only a sales predictor: it forecasts demand, states how
uncertain that forecast is, recommends an inventory decision and estimates its cost.

| Milestone | Scope | Status |
|---|---|---|
| 1. Forecasting foundation | M5 loader, validation, data workspace, baselines, LightGBM, 7 to 60 day forecasts, backtests | Done. Business files can be uploaded, cleaned and saved, in the browser on the live site; forecasting them is next, see the [blueprint checklist](blueprint_checklist.md) |
| 2. Uncertainty | P50, P80, P90, prediction intervals, quantile score, calibration report | Done |
| 3. Cost-aware inventory | Reorder advice, safety stock, service level, purchasing budget, cost simulator, policy comparison | Done, on simulated stock |
| 4. Research | Supplier lead-time risk, new-product forecasts, explained recommendations (SHAP) | Next |
| 5. Decision website | Scenario simulator, supplier insights, decision tracker, PDF reports | Started: seven analysis pages and CSV exports |
| 6. Pilot readiness | FastAPI, PostgreSQL, accounts, store separation, audit history, Docker, CI | Planned |

Monitoring, anomaly detection, store transfers and the assistant follow milestone 4.

## Needs real retailer data

M5 cannot support these honestly, so they wait for a retailer's own records:

- **Demand lost to stockouts.** Needs daily stock or shelf availability. In M5 a zero may
  mean no demand or an empty shelf, and nothing tells them apart.
- **Supplier lead-time analysis.** Needs order and delivery dates.
- **Whether decisions worked.** Needs a record of decisions and what happened next.

## Decisions

- **Next.js on Vercel instead of Streamlit.** Streamlit needs a server that stays running,
  which Vercel does not provide. Models stay in Python.
- **Model chosen on RMSSE.** Most products sell on few days. MAE and WAPE then reward
  forecasts that are too low, which would empty shelves.
- **Website results are committed.** `web/data` and `web/public/data` hold the published
  figures because Vercel builds from Git. Raw data, trained models and backtests are not.
- **Business files stay in the visitor's browser on the live site.** There are no accounts yet, so
  a shared server would let anyone see or add business data. The cleaning rules therefore exist in
  Python and TypeScript, and shared cases check that they agree.
- **Inventory maths exists twice.** Python runs the simulation; TypeScript lets people change
  assumptions instantly. `web/tests` checks they agree on all 30,490 products in stores.

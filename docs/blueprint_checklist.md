# Blueprint checklist

Audit of this repository against the owner's complete development blueprint (18 modules), first
made on 2026-12-28 at commit `4cff47f`. Update a row when its work is tested, not when it is
written. Module numbers follow the complete blueprint, where 16 is the model laboratory.

## Main finding

The forecasting and inventory core exists and is tested, but it only works on M5. A business can
now upload, clean and save its own sales file, but the trained models cannot forecast it yet:

1. The trained model depends on M5 details: SNAP days, US state codes, Walmart's Christmas
   closure and at least 364 days of history.
2. The API runs on this PC only. The live site has no accounts, so it keeps files in the
   visitor's own browser.

So the next work is forecasting on a saved dataset.
The M5 pipeline, models and pages stay as they are.

## Architecture today

| Part | State |
|---|---|
| Website | Next.js 16, static pages, published by Vercel from `main` |
| Python | Run by hand: ingest, backtest, evaluate, forecast, simulate, export |
| Backend API | FastAPI under `/api/v1/datasets`, reachable from this PC only |
| Database | SQLite for saved datasets. PostgreSQL and Docker are not installed on this PC |
| M5 data | Present. All three files match the checksums in the quality report |
| Trained model | Present: `lightgbm-2016-04-24-44befdcf` |
| CI | None |

## Modules

| # | Module | Status | What is missing |
|---|---|---|---|
| 1 | Data workspace | Done, in the browser or on this PC | Shared storage for a team, which needs accounts and hosting |
| 2 | Processing and validation | Done, same rules in the browser and on this PC | |
| 3 | Demand forecasting | M5 done | Forecasts on uploaded data, naive, seasonal naive and random forest models, festival days |
| 4 | Uncertainty | M5 done | Calibration tracking over time. P80 runs slightly low |
| 5 | Stockout-aware demand | Not started | Test on M5 with simulated stockouts whose true demand is known. Real use needs stock history |
| 6 | Cold-start forecasting | Not started | Test on M5 by hiding the history of launched products |
| 7 | Replenishment | Mostly done | Review period, minimum order, pack size, supplier capacity, backorders, alerts |
| 8 | Supplier risk | Not started | A labelled simulation first. Real use needs order and delivery dates |
| 9 | Profit-aware optimization | Mostly done | Cost-aware policy in the replenishment page; order size, pack and budget limits in the simulation |
| 10 | Multi-store optimization | Waiting for data | Store stock, transfer costs and transit times |
| 11 | Financial intelligence | Started | View by product, category and store; working capital |
| 12 | Scenario simulator | Not started | Scenarios run by the real engine, Monte Carlo, saving, export. Assumptions can already be edited |
| 13 | Explanations | Started | SHAP for forecasts. The order calculation is already shown step by step |
| 14 | Decision tracker | Not started | Needs the database |
| 15 | Decision center | Started | One path from upload to decision, alerts, settings. Eight pages exist |
| 16 | Model laboratory | Mostly done | Training history, feature importance and SHAP, drift. Comparison, backtests and chosen model exist |
| 17 | Accounts and security | Not started | All of it: login, roles, separate data per business, audit log, deletion |
| 18 | Integrations, monitoring, deployment | Started | API beyond datasets, monitoring, Docker, CI, staging. CSV export exists on four result pages |

## Conflicts with the blueprint's own rules

- **Recommendations do not use the best policy.** Cost-aware was cheapest in every simulated
  case, but the replenishment page applies one service level to every product.
- **Labels are uneven.** Simulated values carry notices, but values are not consistently
  tagged observed, estimated or simulated.

## Where the blueprint and the repository differ

The blueprint asks to preserve working files and deployment settings, so these stay as they are
unless the owner decides otherwise.

| Topic | Blueprint | Repository | Suggestion |
|---|---|---|---|
| Folders | `frontend`, `backend`, `ml_engine` | `web`, `api`, `src` | Keep. Vercel publishes `web`, and renaming adds no feature |
| Interface tools | Tailwind, Recharts, Lucide | Own CSS and SVG charts | Keep what works; add a tool only when a page needs it |
| Accent colour | Blue and teal | Violet | Owner's choice. A small change, made in one go |
| Validation library | Pandera or Great Expectations | Own checks with tests | Keep |
| Background jobs | Status tracking for long jobs | None | Needed from 1e, first without Redis or Celery |

## First release

| Blueprint requirement | Today |
|---|---|
| 1. Upload sales history | Yes, saved with versions |
| 2. Validate and clean it | Yes |
| 3. Forecast 7, 14 and 30 days | M5 only |
| 4. Compare a baseline with an ML model | M5 only |
| 5. Inspect uncertainty | M5 only |
| 6. Enter stock and cost assumptions | Yes, by hand |
| 7. Receive replenishment advice | M5 only |
| 8. Compare policies by modeled cost | M5 only, fixed cases |
| 9. Scenario simulator | No |
| 10. See why an order was recommended | Yes, for the calculation |
| 11. Save decisions and compare outcomes | No |
| 12. Export a business report | CSV only, no PDF |

## Build order

Each step ends tested, with this file updated.

### Milestone 1, remaining part: a business's own data

- [x] 1a. Read CSV and Excel in Python, detect columns, map them by hand, preview.
- [x] 1b. Validate and clean: missing days stay missing, every change is logged, the original
      file is never modified, quality score and report.
- [x] 1c. Seasonality check and pass or fail; save datasets with versions and a source label.
- [x] 1d. Versioned API (`/api/v1/datasets`) and the data workspace page, which on the live site
      saves in the visitor's own browser.
- [ ] 1e. Forecast an uploaded dataset with general features, always against naive and seasonal
      naive baselines. Runs in the background with a visible status.
- [ ] 1f. CI that runs the Python and web tests.

### Later milestones

- [ ] 2. Uncertainty for uploaded data; revisit the low P80.
- [ ] 3. Review period, order size and pack limits; cost-aware advice; financial view by product.
- [ ] 4. Cold-start forecasts and demand recovery, both tested on M5; labelled supplier simulation.
- [ ] 5. Scenario simulator, SHAP, decision tracker, PDF report.
- [ ] 6. Accounts, hosting, monitoring, backups, browser tests with Playwright. Module 10 when data
      allows.

## Decisions

- **Database (decided).** SQLAlchemy with a local SQLite file while developing, and PostgreSQL
  when the API is hosted. The tables have only been tested on SQLite. Before hosting, test them on
  PostgreSQL and add a migration tool, because tables are now created but never altered.
- **Where uploads run (decided).** Until accounts exist (module 17), the live site saves only in
  the visitor's own browser and the API runs only on this PC.
- **Cleaning rules exist twice (accepted cost).** The browser cannot run the Python code, so the
  rules are repeated in TypeScript. Shared cases in `web/tests/workspace-cases.json` prove that
  both agree.

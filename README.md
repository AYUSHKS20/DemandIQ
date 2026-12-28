# DemandIQ

Retail demand forecasting and inventory decision support, built on the M5 Walmart dataset.

DemandIQ goes beyond predicting sales: it compares forecasting models, states how uncertain
demand is, recommends what to order and tests stock policies by simulated cost.

Live site: https://demand-iq-theta.vercel.app

Picking the project up again? Start with the [handover](docs/handover.md).

## What works today

- **Demand intelligence.** Forecasts for 7, 14, 30 and 60 days for 30,490 products in stores,
  with P50, P80, P90 and 90% ranges. Seven single models and an ensemble compared by
  backtesting on real sales.
- **Inventory intelligence.** Stock risk, reorder points, safety stock, order quantities and a
  purchasing budget, all recalculated in the browser when assumptions change.
- **Financial intelligence.** Four stock policies replayed on real sales, by simulated cost.
- **Data workspace.** Reads a CSV or Excel sales file, matches its columns, cleans it, checks
  whether it can be forecast and keeps every version. Days without a record stay unknown instead
  of counting as zero sales. On the live site everything stays in the visitor's own browser and
  nothing is uploaded. On your own computer it can also save through a local API. In the
  browser, daily sales get a simple weekday forecast. The trained models do not use saved
  datasets yet.

## Results

Final test: the last 60 days of sales, which no modelling choice used. Error is WAPE, the
total absolute error as a share of sales; lower is better.

| Model | One product in one store | RMSSE | All sales together |
|---|---|---|---|
| LightGBM (chosen) | 75.1% | 0.812 | 5.0% |
| XGBoost | 75.2% | 0.812 | |
| Exponential smoothing | 75.9% | 0.822 | |
| Ensemble | 76.1% | 0.814 | |
| Moving average | 77.9% | 0.834 | 13.6% |
| LSTM | 80.1% | 0.836 | |

Single products are hard to predict because 64% of days have no sale, and there the gain over
simple methods is small. Exponential smoothing even beats LightGBM on MASE (1.224 against
1.279). The clear gain is on combined sales. ARIMA and SARIMA ran on a 200-series sample and
did not beat LightGBM on RMSSE.

The 90% ranges for one product in one store held 90% to 91% of test outcomes. P80 held 74% to
79%, so it runs slightly low, most at 60 days. The range method was corrected once after its
first test results had been seen, so these coverage figures are not fully independent.

**Simulated** cost of four stock policies over 22 weeks of real sales, with assumed lead times
and costs:

| Policy | Total cost | Demand met |
|---|---|---|
| Traditional | $667,684 | 96.8% |
| Forecast-based | $601,676 | 97.6% |
| Uncertainty-aware | $541,916 | 98.5% |
| Cost-aware | $524,907 | 98.7% |

Cost-aware stayed cheapest under all four alternative assumption sets, by 12% to 37%
against traditional. These figures compare policies; they are not achieved savings.

## Setup

Requires Python 3.11.

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

On Windows, keep the project in a short path such as `C:\code\DemandIQ`. SHAP's
dependency Numba cannot load when the full path is very long.

## Get the data

```powershell
python -m scripts.download_m5
python -m scripts.ingest_m5
```

The first command downloads about 50 MB from a public mirror and checks its checksum. You
can instead place the Kaggle files `sales_train_validation.csv`, `calendar.csv` and
`sell_prices.csv` in `data/raw/m5/`. Raw files are never modified, and data stays out of
Git. Fields are explained in the [data dictionary](docs/data_dictionary.md).

## Prepare a business's own sales file

On the [live site](https://demand-iq-theta.vercel.app/upload), files up to 50 MB are read and
saved inside the browser. They never leave it, so other devices cannot see them, and clearing
browsing data deletes them.

To save on your computer instead, with larger files and data the Python models can use, start the
API and the site in two terminals and open http://localhost:3000/upload:

```powershell
python -m uvicorn api.main:app
```

```powershell
cd web
npm run dev
```

The API answers only this computer and only the DemandIQ site on port 3000. It has no accounts,
so do not make it reachable from other computers. Its endpoints are listed at
http://127.0.0.1:8000/docs. A site built with `npm run build` saves in the browser unless
`NEXT_PUBLIC_API_URL` is set while building.

The cleaning rules exist twice: in `src/workspace` and, for the browser, in `web/lib/browser`.
Tests check that both give the same result on the same files. After changing a rule, change both
and run `python -m scripts.export_workspace_cases`.

The same steps as commands:

```powershell
python -m scripts.prepare_sales "C:\path\to\sales.xlsx" --preview
python -m scripts.prepare_sales "C:\path\to\sales.xlsx" --name "My shop" --source business
python -m scripts.datasets
```

The preview shows which column was matched to which field and saves nothing. Correct a match
with `--map product="Item Code"`. The file needs a date, a product and units sold; store, price,
promotion, stock and supplier columns are optional.

The second command saves the file as a dataset. A new dataset needs a source label: `business`,
`demo` (simulated) or `public`. Saving under a known name adds a version, and old versions are
never changed. The third command lists datasets; add a name to see its versions, and
`--version 2` to read one report.

Everything stays on this computer in `data/workspace/`, which is kept out of Git: a SQLite
database (`demandiq.db`) and one folder per version under `files/`.

| File | Content |
|---|---|
| `original.*` | The file as received |
| `sales.parquet` | Usable sales, each marked `observed` or `assumed_zero` |
| `set_aside.csv` | Rows that could not be used, with the reason |
| `changes.csv` | Corrected or emptied values, before and after |
| `gaps.csv` | Periods without a record |
| `series.csv` | Whether each product in each store can be forecast, or why not |
| `report.md`, `report.json` | Quality report, readiness checks and seasonality |

A dataset that fails an essential check is still saved, so the problem can be seen, but models
cannot load it for training. The limits are in `configs/workspace.yaml`.

Some files can be read in two ways that give different numbers. The command then stops and asks:

- `--dates dmy` or `mdy` when 03/04/2026 could mean April or March.
- `--repeated-rows combine` when each row is a separate sale, such as an invoice line, or
  `set_aside` when there should be one row per day.
- `--missing zero` only if a missing row in your file means that nothing was sold. Otherwise
  gaps stay gaps.

## Train and evaluate

Run in this order after ingestion. Results go to `models/`, which stays out of Git.

```powershell
python -m pip install -r requirements-lstm.txt
python -m scripts.backtest
python -m scripts.evaluate
python -m scripts.forecast
python -m scripts.simulate_inventory
python -m scripts.export_forecasts
```

`scripts.tune_lightgbm` repeats the parameter search saved in `configs/lightgbm_tuned.json`.
On an 8-core laptop the whole sequence takes roughly 10 minutes.

## Website

Requires Node.js 22 or later. The pages read result files in `web/data` and
`web/public/data`. They are committed because Vercel builds from Git, so the site runs
without downloading M5. `scripts.export_web` and `scripts.export_forecasts` refresh them.

```powershell
cd web
npm install
npm run dev
```

Then open http://localhost:3000. On Vercel, set the project's Root Directory to `web`.

## Tests

```powershell
python -m pytest   # the LSTM test is skipped without requirements-lstm.txt
ruff check .
cd web
npm test
```

## Structure

| Folder | Purpose |
|---|---|
| `configs/` | Dataset, forecasting, inventory and readiness settings |
| `src/` | Python logic: preprocessing, business files (`workspace`), forecasting, optimization, simulation, analytics |
| `web/` | Next.js website |
| `scripts/` | Commands you run |
| `database/` | Tables for saved datasets. SQLite for now, PostgreSQL when hosted |
| `api/` | FastAPI service for saved datasets, local only |
| `tests/` | Automated tests |
| `docs/` | Handover, roadmap and data dictionary |

## Data limits

M5 has no stock levels, stockouts, supplier data or product costs. Results that depend on
them are labelled as simulated or come from assumptions you can change.

Data: M5 Forecasting competition, provided by Walmart and hosted by the University of
Nicosia on Kaggle. Check the competition rules before any commercial use.

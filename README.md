# DemandIQ

Retail demand forecasting and inventory decision support, built on the M5 Walmart dataset.

DemandIQ aims to go beyond predicting sales: compare forecasting models, estimate demand
uncertainty, recommend replenishment quantities and test inventory policies by simulated
cost. It is built in stages, see the [roadmap](docs/roadmap.md).

## What works today

- Reproducible ingestion of the real M5 files: 3,049 products, 10 stores and
  58.3 million daily rows.
- Validation that stops on ambiguous data rather than guessing, plus a data quality report.
- A website overview of real historical sales by store, category and period.

Forecasting, inventory and simulation are not built yet, so no model results are claimed.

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

## Website

Requires Node.js 22 or later. The page reads `web/data/overview.json`, which is included,
so it runs without downloading M5. Refresh that file with `python -m scripts.export_web`.

```powershell
cd web
npm install
npm run dev
```

Then open http://localhost:3000. On Vercel, set the project's Root Directory to `web`.

## Tests

```powershell
python -m pytest
ruff check .
```

## Structure

| Folder | Purpose |
|---|---|
| `configs/` | Dataset settings |
| `src/` | Python logic. `preprocessing/` and `analytics/` are in use; other folders await their stage |
| `web/` | Next.js website |
| `scripts/` | Commands you run |
| `api/`, `database/` | Planned FastAPI service and PostgreSQL models |
| `tests/` | Automated tests |
| `docs/` | Roadmap and data dictionary |

## Data limits

M5 has no stock levels, stockouts, supplier data or product costs. Results that depend on
them will be labelled as simulations or user inputs.

Data: M5 Forecasting competition, provided by Walmart and hosted by the University of
Nicosia on Kaggle. Check the competition rules before any commercial use.

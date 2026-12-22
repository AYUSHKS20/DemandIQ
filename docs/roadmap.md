# Roadmap

| Stage | Scope | Status |
|---|---|---|
| 1 | Repository, environment and ingestion pipeline | Done |
| 2 | Exploratory analysis | Next |
| 3 | Feature engineering with leakage checks | Planned |
| 4 | Baselines: moving average, exponential smoothing, ARIMA, SARIMA | Planned |
| 5 | XGBoost, LightGBM, LSTM and ensemble | Planned |
| 6 | Rolling-origin evaluation and SHAP explanations | Planned |
| 7 | Quantile and conformal prediction intervals | Planned |
| 8 | Safety stock, reorder point, EOQ and replenishment | Planned |
| 9 | Inventory simulation and policy cost comparison | Planned |
| 10 | What-if scenarios | Planned |
| 11 | Interactive dashboard | Started early: overview page |
| 12 | FastAPI and PostgreSQL | Planned |
| 13 | Anomaly detection, monitoring and drift | Planned |
| 14 | Full test suite, CI, Docker and deployment | Planned |

ABC-XYZ classification, supplier intelligence, store transfers and the assistant follow
once the forecasts and inventory engine they depend on exist.

## Decisions

- **Next.js on Vercel instead of Streamlit.** Streamlit needs a server that stays running,
  which Vercel does not provide. Models and the API stay in Python.
- **No invented numbers.** Every figure comes from data, a trained model or a labelled
  simulation. Sections without results yet say so.

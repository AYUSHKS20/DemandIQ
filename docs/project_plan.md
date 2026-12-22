# Project plan

The owner's original instructions, kept as written. Where they differ from what was built,
the reasons are in the [roadmap](roadmap.md).

PROJECT: DemandIQ
Intelligent Demand Forecasting & Inventory Optimization Platform
Act as a Senior Data Scientist, Machine Learning Engineer, Backend Engineer and SaaS Product Architect.
I want to build a production-quality, enterprise-grade retail intelligence platform called DemandIQ.
This must not be a basic sales prediction project or a static dashboard. It should be a comprehensive Machine Learning and Decision Intelligence system that predicts product demand, optimizes inventory, estimates business risks, evaluates financial impact and generates actionable recommendations.
Build the application incrementally, with clean architecture, reusable components, tested ML pipelines and professional documentation.
Do not generate fake model metrics, fake business results or fabricated predictions. All results displayed in the application must come from actual data, trained models or explicitly labelled simulations.

## 1. PRODUCT OBJECTIVE

DemandIQ should help retail businesses answer:

1. How much demand will each product generate in the next 7, 14, 30 and 60 days?
2. Which products are likely to experience stockouts?
3. Which products are overstocked?
4. How much inventory should be maintained?
5. When should a business reorder products?
6. What quantity should be ordered?
7. How can inventory holding and stockout costs be reduced?
8. Which forecasting model performs best?
9. What factors influence demand?
10. How will different business scenarios affect inventory and profitability?

The application should support product-level, store-level and category-level analytics.
Primary dataset: M5 Walmart Forecasting Dataset.
Dataset files:

* sales_train_validation.csv
* calendar.csv
* sell_prices.csv

The system must also support an extensible data pipeline for future datasets.

## 2. TECHNOLOGY STACK

Use the following technologies:
Data Science and Machine Learning

* Python 3.11
* Pandas
* NumPy
* Matplotlib
* Seaborn
* Scikit-learn
* Statsmodels
* XGBoost
* LightGBM
* PyTorch for LSTM experiments
* SHAP for model explainability
* Optuna for hyperparameter tuning

Backend

* FastAPI
* Pydantic
* Python
* REST APIs

Frontend and Dashboard

* Streamlit for the initial dashboard
* Plotly for interactive visualizations
* Custom CSS for premium styling

Database

* PostgreSQL
* SQLAlchemy

Engineering and Deployment

* Git and GitHub
* Docker
* Pytest
* Environment variables
* GitHub Actions for CI

Do not introduce unnecessary technologies. Keep the initial implementation manageable and modular.

## 3. MAIN APPLICATION MODULES


### MODULE A: EXECUTIVE OVERVIEW DASHBOARD

Create a professional business intelligence dashboard displaying:

* Total products
* Total stores
* Total recorded sales
* Forecasted demand
* Revenue estimates where price data is available
* Inventory value where inventory inputs are available
* Products at stockout risk
* Products with excess inventory
* Forecasting model performance

Include:

* KPI cards
* Sales trend charts
* Demand distribution charts
* Store comparison
* Category performance
* High-risk product table
* Recent system alerts

Add filters for:

* Store
* Product
* Product category
* Date range
* Forecast horizon

All dashboard figures must be calculated from actual loaded data.

### MODULE B: DEMAND FORECASTING ENGINE

Build a multi-horizon demand forecasting system.
Forecasting horizons:

* 7 days
* 14 days
* 30 days
* 60 days

Support:

* Individual product forecasting
* Store-level forecasting
* Category-level forecasting
* Aggregated demand forecasting

Implement the following models:

1. Moving Average
2. Exponential Smoothing

## 3. ARIMA


## 4. SARIMA

5. XGBoost
6. LightGBM

## 7. LSTM

8. Ensemble Forecasting

Feature engineering must include:

* Lag 1
* Lag 7
* Lag 14
* Lag 28
* Rolling mean 7 days
* Rolling mean 14 days
* Rolling mean 28 days
* Rolling standard deviation
* Day of week
* Month
* Week of year
* Holiday indicators
* Event indicators
* Price
* Price changes
* Promotion-related variables when available

Prevent future data leakage. Use chronological splits and rolling-origin validation.
Create a model comparison table showing:

* MAE
* RMSE
* WAPE
* MASE
* RMSSE where applicable
* Training time
* Prediction time

Use appropriate metrics for intermittent and zero-heavy demand. Handle zero denominators safely.
Automatically select a model using validation performance, not training performance.

### MODULE C: PROBABILISTIC FORECASTING

Add demand uncertainty estimation.
Support:

* Lower demand estimate
* Median demand forecast
* Upper demand estimate
* Prediction intervals
* Quantile forecasting

Visualize historical sales and future prediction intervals.
Use appropriate methods such as quantile regression, conformal prediction or probabilistic model outputs.
Clearly distinguish prediction intervals from guaranteed demand bounds.

### MODULE D: INVENTORY OPTIMIZATION ENGINE

Build an inventory decision-support module.
Implement:
1. Reorder Point Calculation
ROP = Average Daily Demand × Lead Time + Safety Stock
2. Safety Stock
Implement safety stock based on demand variability, lead-time variability and target service levels when the required inputs are available.
3. Economic Order Quantity
EOQ = sqrt((2 × Annual Demand × Ordering Cost) / Annual Holding Cost per Unit)
4. Inventory Position
Inventory Position = Available Stock + On Order − Backorders
5. Replenishment Recommendations
Generate:

* Recommended reorder quantity
* Reorder timing
* Target inventory level
* Safety stock
* Reorder point
* Estimated replenishment cost

Allow users to configure:

* Supplier lead time
* Ordering cost
* Holding cost
* Stockout penalty
* Target service level
* Current stock
* Incoming inventory

Never use arbitrary inventory assumptions without showing that they are simulated or user-provided.

### MODULE E: STOCKOUT AND OVERSTOCK INTELLIGENCE

Create a risk monitoring system.
Detect:

* Low-stock products
* Products approaching reorder points
* Products with unusually high demand
* Potential stockout situations
* Excess inventory
* Slow-moving products
* Dead stock
* Products with declining demand

Create risk classifications:

* Critical
* High
* Medium
* Low

Include risk explanations and recommended actions.
Since the M5 dataset does not contain complete historical inventory records, use clearly documented inventory simulations for stockout evaluation. Do not claim actual historical stockouts without supporting inventory data.

### MODULE F: ABC-XYZ PRODUCT CLASSIFICATION

Implement inventory segmentation.
ABC classification:

* A: High-value products
* B: Medium-value products
* C: Low-value products

XYZ classification:

* X: Stable demand
* Y: Moderately variable demand
* Z: Highly variable demand

Calculate classifications using configurable thresholds.
Display:

* Product classification
* Revenue contribution
* Demand variability
* Recommended inventory policy

Create interactive ABC-XYZ visualizations.

### MODULE G: FINANCIAL AND COST ANALYTICS

Create a financial intelligence module.
Include:

* Demand-based revenue estimates
* Gross profit estimates where product costs are available
* Inventory holding cost
* Ordering cost
* Stockout cost
* Overstock cost
* Estimated lost sales
* Total inventory cost
* Inventory turnover
* Service level

Compare:

1. Traditional inventory policy
2. Forecast-based inventory policy
3. Uncertainty-aware inventory policy

Use inventory simulations to compare the financial outcomes.
Display actual inputs, simulation assumptions and calculated outputs separately.

### MODULE H: WHAT-IF SCENARIO SIMULATOR

Create an interactive simulation interface.
Allow users to modify:

* Expected demand growth
* Supplier lead time
* Selling price
* Product cost
* Ordering cost
* Holding cost
* Safety stock
* Target service level
* Purchasing budget

Example scenarios:

1. What if demand increases by 20%?
2. What if supplier lead time doubles?
3. What if product prices decrease by 10%?
4. What if inventory budget decreases by 15%?
5. What if safety stock increases?

Display:

* Forecast changes
* Inventory requirements
* Replenishment changes
* Cost changes
* Stockout risk
* Estimated profit impact

Allow comparison between baseline and modified scenarios.

### MODULE I: EXPLAINABLE AI

Integrate SHAP-based explainability for supported tree-based forecasting models.
Provide:

* Global feature importance
* Local prediction explanations
* SHAP summary plots
* Feature contribution charts
* Historical trend explanations

Show why a particular product's demand prediction increased or decreased.
Do not present feature importance as proof of causality.

### MODULE J: ANOMALY DETECTION

Implement anomaly detection using:

* Isolation Forest
* Time-series residual analysis
* Statistical outlier detection

Detect:

* Sudden sales spikes
* Unusual sales drops
* Abnormal pricing
* Unexpected demand changes
* Potential data quality issues

Display anomalies with dates, severity and explanations.

### MODULE K: MODEL MONITORING AND DRIFT

Create a monitoring module.
Monitor:

* Forecasting error over time
* Prediction bias
* Data distribution changes
* Feature drift
* Model performance degradation

Create drift alerts and model retraining recommendations.
Implement a reproducible retraining workflow. Do not automatically replace production models without validation.

### MODULE L: SUPPLIER INTELLIGENCE

Create an extensible supplier management module using a separate supplier dataset.
Support:

* Supplier identification
* Supplier lead times
* Supplier delivery reliability
* Procurement costs
* Supplier comparisons
* Delayed delivery analysis

Recommend suppliers based on configurable criteria.
Label simulated supplier data clearly.

### MODULE M: MULTI-STORE INVENTORY REDISTRIBUTION

Create an optimization module for inventory transfers between stores.
Identify:

* Stores with excess inventory
* Stores experiencing shortages
* Transfer quantities
* Estimated transfer costs
* Potentially avoided stockouts

Compare inter-store transfers against new procurement.
Use optimization algorithms where appropriate.

### MODULE N: AI BUSINESS ASSISTANT

Build an AI-powered business assistant that can answer questions about DemandIQ data.
Example questions:

* Which products have the highest demand next week?
* Which products require replenishment?
* Which stores have the highest inventory risk?
* Which forecasting model performs best?
* What happens if demand increases by 20%?
* Which products have highly unpredictable demand?

The assistant must retrieve information from the actual application database and forecasting results.
It must not invent numerical answers.
Provide clear explanations and identify the data period used.

## 4. USER INTERFACE DESIGN

Design a premium enterprise SaaS dashboard.
Design direction:

* Modern enterprise analytics interface
* Dark navy and white foundation
* Green for healthy indicators
* Amber for warnings
* Red for critical alerts
* Clean typography
* Rounded cards
* Professional data tables
* Subtle shadows
* Responsive layout

Sidebar navigation:

1. Overview
2. Demand Forecasting
3. Inventory Intelligence
4. Replenishment Center
5. Product Analytics
6. Store Analytics
7. Financial Intelligence
8. Scenario Simulator
9. Model Laboratory
10. Anomaly Detection
11. Model Monitoring
12. Supplier Intelligence
13. AI Assistant
14. Settings

Provide interactive filters and charts throughout the application.
Avoid unnecessary animations and decorative elements that reduce usability.

## 5. DATA PIPELINE

Create a modular data processing pipeline.
Stages:

1. Data ingestion
2. Schema validation
3. Missing value handling
4. Duplicate detection
5. Data type correction
6. Date processing
7. Product and store mapping
8. Feature engineering
9. Processed data generation
10. Data quality reporting

The pipeline must be reproducible and support rerunning without corrupting the original data.
Create a data dictionary explaining every important field.

## 6. BACKEND AND DATABASE ARCHITECTURE

Use FastAPI to expose endpoints for:

* Dataset upload
* Data validation
* Forecast generation
* Model comparison
* Inventory recommendations
* Product analytics
* Store analytics
* Scenario simulation
* Model monitoring

Use PostgreSQL to store:

* Product metadata
* Store metadata
* Forecast results
* Inventory inputs
* Replenishment recommendations
* Supplier information
* Simulation results
* Model metadata

Use SQLAlchemy and Pydantic for structured data handling and validation.

## 7. EXPORT AND REPORTING

Allow users to:

* Export forecasts to CSV
* Download inventory recommendations
* Export product-level analytics
* Generate PDF business reports
* Export model comparison results
* Generate scenario comparison reports

Reports should include the date range, model version and assumptions.

## 8. TESTING AND ENGINEERING QUALITY

Implement:

* Unit tests
* Data validation tests
* Forecasting tests
* Inventory formula tests
* API tests
* Integration tests

Check for:

* Data leakage
* Missing values
* Invalid inventory quantities
* Negative predictions where demand cannot be negative
* Incorrect date alignment
* Model prediction failures

Use logging and meaningful error messages.

## 9. PROJECT STRUCTURE

Organize the repository as follows:
DemandIQ/
├── data/
│ ├── raw/
│ ├── processed/
│ └── samples/
├── notebooks/
├── src/
│ ├── preprocessing/
│ ├── forecasting/
│ ├── optimization/
│ ├── simulation/
│ ├── explainability/
│ ├── anomaly_detection/
│ └── monitoring/
├── dashboard/
│ ├── pages/
│ ├── components/
│ └── assets/
├── api/
│ ├── routes/
│ ├── schemas/
│ └── services/
├── database/
├── models/
├── reports/
├── tests/
├── configs/
├── scripts/
├── Dockerfile
├── docker-compose.yml
├── requirements.txt
├── .env.example
├── .gitignore
└── README.md

## 10. DEVELOPMENT ROADMAP

Build in these stages:
Stage 1: Repository and environment setup.
Stage 2: Dataset acquisition and EDA.
Stage 3: Data cleaning and feature engineering.
Stage 4: Baseline forecasting.
Stage 5: Advanced ML forecasting.
Stage 6: Forecast evaluation and explainability.
Stage 7: Probabilistic forecasting.
Stage 8: Inventory optimization.
Stage 9: Inventory simulation and financial analysis.
Stage 10: Scenario simulator.
Stage 11: Interactive dashboard.
Stage 12: API and database integration.
Stage 13: Monitoring and anomaly detection.
Stage 14: Testing and deployment.
Do not attempt to implement all stages in one response.

## 11. IMPORTANT DEVELOPMENT INSTRUCTIONS


1. First inspect the existing GitHub repository and its current structure.
2. Do not overwrite or delete existing files without explaining why.
3. Work in small, independently testable milestones.
4. Before writing code, explain the objective of the milestone.
5. Provide complete code for each new or modified file.
6. Explain where every file should be placed.
7. Explain how to install dependencies and run the code.
8. Test the implementation and fix errors before moving forward.
9. Use real dataset fields and verify schema assumptions.
10. Never fabricate model accuracy or financial savings.
11. Avoid unnecessary abstractions and overengineering.
12. Maintain clear Git commits after each completed milestone.
13. Keep large datasets, secrets and generated artifacts out of Git.
14. Update the README with every significant feature.
15. Build a working system before adding cosmetic features.


## 12. FIRST TASK

Do not build the entire platform immediately.
Start by:

1. Inspecting the existing GitHub repository.
2. Checking installed development tools.
3. Creating a clean and scalable project structure.
4. Setting up the Python virtual environment.
5. Creating requirements.txt and .gitignore.
6. Preparing the initial README.
7. Establishing the dataset ingestion pipeline.
8. Testing the initial setup.

After completing these tasks, stop and provide:

* Files created
* Commands executed
* Tests performed
* Errors encountered and fixed
* Next development milestone

The objective is to build DemandIQ into a technically rigorous, fully functional, deployable retail forecasting and inventory optimization platform suitable for a serious Data Science and Machine Learning engineering portfolio.

## Gap-driven development plan

Gap-driven development plan
Based on the research gaps, I would upgrade DemandIQ from a conventional demand forecasting and inventory dashboard into an AI-powered Inventory Decision Intelligence Platform.
The biggest change is this:
Old direction: Predict future product sales and display them on a dashboard.
New direction: Predict demand, quantify uncertainty, recommend inventory decisions, estimate their financial impact, and learn whether those decisions actually worked.
I recommend building around three core innovations:

1. Demand Intelligence: More reliable demand forecasts, including uncertainty and potential lost demand caused by stockouts.
2. Inventory Intelligence: Cost-aware replenishment, dynamic safety stock, supplier lead-time risk and eventually multi-store transfers.
3. Financial Intelligence: Compare decisions by their expected inventory cost and track actual business outcomes.

We should not try to implement every advanced research idea at once. The plan below separates what to build now, what to research, and what to add when real retailer data becomes available.

## Milestone plan

Milestone 1 — Reliable forecasting foundation (Build first)

Establish trustworthy data ingestion, forecasting and model evaluation.

Deliverables: M5 data loader, upload interface, data validation, baseline models, LightGBM forecasting, 7/14/30-day forecasts and backtesting.
Milestone 2 — Uncertainty-aware forecasting

Move beyond single-number predictions.

Deliverables: P50/P80/P90 forecasts, prediction intervals, quantile evaluation, forecast confidence and calibration reporting.
Milestone 3 — Profit-aware inventory optimization

Connect forecasts to business decisions.

Deliverables: Reorder recommendations, dynamic safety stock, service-level controls, purchase constraints, inventory cost simulator and comparison against a baseline policy.
Milestone 4 — Research differentiation

Implement capabilities that address the research gaps.

Deliverables: Stockout-aware demand estimation when availability data exists, variable supplier lead-time analysis, cold-start forecasts and explainable recommendations.
Milestone 5 — Decision Intelligence website

Turn the ML pipeline into a usable product.

Deliverables: Decision Center, Scenario Simulator, Supplier Insights, Model Laboratory, Decision Tracker, exportable reports and a polished business dashboard.
Milestone 6 — Commercial pilot readiness

Prepare the product for real businesses.

Deliverables: User accounts, business/store separation, secure data handling, onboarding, audit history, API integrations and a pilot measurement framework.

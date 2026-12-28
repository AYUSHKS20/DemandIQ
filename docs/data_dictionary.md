# Data dictionary

Produced by `python -m scripts.ingest_m5` in `data/processed/m5/`. Source: M5 Walmart
Forecasting Dataset, sales from 2011-01-29 to 2016-04-24.

## sales/ (one Parquet file per store)

One row per item, store and day.

| Field | Type | Meaning |
|---|---|---|
| store_id | text | Store, e.g. `CA_1`. Stored in the folder name. |
| item_id | category | Product, e.g. `FOODS_1_001` |
| date | date | Calendar day |
| units_sold | int32 | Units sold. Zero means no recorded sale; it does not prove a stockout. |
| sell_price | float64 | Price in USD for that week. Null when none was published. |
| is_listed | bool | True when a price exists. False normally means not yet launched in that store. |

## calendar.parquet

| Field | Type | Meaning |
|---|---|---|
| date | date | Calendar day, through 2016-06-19 so future events are known |
| day_number | int16 | Matches the raw `d_1`, `d_2`, ... columns |
| wm_yr_wk | int32 | Walmart week number, used to join prices |
| day_of_week | int8 | Monday is 0, Sunday is 6 |
| month, year | integer | Derived from the date |
| event_name_1/2, event_type_1/2 | text | Holiday or event, null when there is none |
| is_event | bool | True when any event falls on the day |
| snap_CA, snap_TX, snap_WI | bool | SNAP food-benefit purchases allowed in that state |

## products.parquet and stores.parquet

| Field | Meaning |
|---|---|
| item_id, dept_id, cat_id | Product, its department and its category |
| store_id, state_id | Store and its state |

## Prepared business sales (`data/workspace/files/<version>/sales.parquet`)

Produced by `python -m scripts.prepare_sales`. One row per product, store and date. Optional
fields appear only when the file has them.

| Field | Meaning |
|---|---|
| date, product, store | Store is `MAIN` when the file has no store column |
| units | Units sold |
| units_source | `observed` from the file, or `assumed_zero` for a gap the user said means no sale |
| is_outlier | Units far above the product's usual sales. Flagged, not changed |
| price, promotion, on_hand, stockout, supplier, order_date, delivery_date | Optional. Empty when missing or impossible |
| source_rows | Rows added together, only when repeated rows were combined |

## Not in this dataset

Stock levels, stockouts, supplier lead times, product costs and promotions flags are not
recorded. Any inventory or cost result must therefore be labelled as a simulation or
based on values the user provides.

## Website product files (`web/public/data/items/`)

One JSON file per store, plus `ALL.json`. Each field is a list in the same product order.

| Field | Meaning |
|---|---|
| expected | Forecast units over the next 7, 14, 30 and 60 days |
| p50, p80, p90 | Demand should stay at or below this level 50%, 80% or 90% of the time |
| lower, upper | 90% range |
| price | Last known price in USD |
| onHand, onOrder | **Simulated** stock and incoming units, per store only |

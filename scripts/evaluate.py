"""Score the backtests and choose a model. Run: python -m scripts.evaluate"""

import json
import logging

import numpy as np

from src.forecasting import evaluation as ev
from src.forecasting import intervals
from src.forecasting.settings import BACKTEST_DIR, load_builder, load_settings

OUTPUT = BACKTEST_DIR.parent / "evaluation.json"


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    settings = load_settings()
    builder = load_builder(settings)
    last, horizons = builder.panel.last_day, settings["report_horizons"]
    validation_offsets, test_offset = settings["validation_offsets"], settings["test_offset"]
    panel = np.load(BACKTEST_DIR / "panel_rows.npy")

    everything, sample, errors, folds = {}, {}, {}, {}
    for offset in [*validation_offsets, test_offset]:
        folder, cutoff = BACKTEST_DIR / f"offset_{offset}", last - offset
        fold = folds[offset] = ev.load_fold(folder)
        rows = np.flatnonzero(builder.launched(cutoff))
        everything[offset] = ev.score_fold(
            builder, cutoff, {k: v[rows] for k, v in fold.items()}, rows, horizons
        )
        on_panel = {name: forecast[panel] for name, forecast in fold.items()}
        on_panel |= {name: np.load(folder / f"{name}.npy") for name in ev.PANEL_MODELS}
        sample[offset] = ev.score_fold(builder, cutoff, on_panel, panel, horizons)

    validation = ev.average([everything[o] for o in validation_offsets])
    winner = ev.choose_model(validation)
    for offset, fold in folds.items():
        errors[offset] = {
            name: ev.aggregate_errors(builder, last - offset, fold[name])
            for name in {winner, "moving_average"}
        }

    def level_wape(name: str) -> dict[str, float]:
        return {
            level: float(np.abs(f - a).sum() / a.sum())
            for level, (a, f) in errors[test_offset][name].items()
        }

    bands = ev.fit_daily_bands([errors[o][winner] for o in validation_offsets])
    quantiles, reports = settings["quantiles"], {}
    for key, all_stores in (("itemStore", False), ("product", True)):
        load = [
            ev.calibration_fold(builder, o, BACKTEST_DIR / f"offset_{o}", all_stores)
            for o in [*validation_offsets, test_offset]
        ]
        cutoff = last - test_offset
        past = builder.panel.sales[:, cutoff - 90 : cutoff + 1]
        if all_stores:
            past = ev.sum_over_stores(past, ev.product_index(builder)[1])
        else:
            past = past[builder.launched(cutoff)]
        baseline = intervals.historical_quantiles(past, quantiles)
        reports[key] = ev.interval_report(load[:-1], load[-1], quantiles, baseline)

    dates = builder.panel.calendar["date"].dt.strftime("%Y-%m-%d")
    result = {
        "winner": winner,
        "selection": "Lowest average RMSSE over 60 days on the validation folds",
        "folds": [
            {
                "role": "test" if o == test_offset else "validation",
                "trainedThrough": dates[last - o],
                "forecastThrough": dates[last - o + 60],
            }
            for o in [*validation_offsets, test_offset]
        ],
        "allSeries": {
            "series": int(builder.launched(last - test_offset).sum()),
            "validation": validation,
            "test": everything[test_offset],
        },
        "panel": {
            "series": len(panel),
            "validation": ev.average([sample[o] for o in validation_offsets]),
            "test": sample[test_offset],
        },
        "timing": ev.load_timing(BACKTEST_DIR / f"offset_{test_offset}"),
        "testWapeByLevel": {name: level_wape(name) for name in (winner, "moving_average")},
        "intervals": reports,
        "dailyBandCoverage": ev.daily_band_coverage(bands, errors[test_offset][winner]),
    }
    OUTPUT.write_text(json.dumps(result, indent=1), encoding="utf-8")

    for title in ("allSeries", "panel"):
        for part in ("validation", "test"):
            print(f"\n{title} ({result[title]['series']} series), {part}, 60 days")
            for name, scores in result[title][part].items():
                row = scores[60]
                print(f"  {name:22}" + "".join(f"{k} {v:7.4f}  " for k, v in row.items()))
    print("\nchosen:", winner)
    print("test WAPE by level:", json.dumps(result["testWapeByLevel"], indent=1))
    print("daily band coverage:", result["dailyBandCoverage"])
    for key, rows in reports.items():
        print(
            key,
            [
                (r["end"], round(r["coverage"], 3), [round(v, 3) for v in r["byVolume"]])
                for r in rows
            ],
        )


if __name__ == "__main__":
    main()

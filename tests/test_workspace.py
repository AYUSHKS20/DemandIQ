"""Business sales files. All values are made up for testing only."""

import json
from datetime import date, datetime

import numpy as np
import pandas as pd
import pytest
from openpyxl import Workbook

from scripts.datasets import main as show_datasets
from scripts.prepare_sales import main
from src.preprocessing.cleaning import DataValidationError
from src.preprocessing.pipeline import sha256
from src.workspace import values
from src.workspace.columns import suggest_columns
from src.workspace.periods import find_frequency, to_date, to_period, weekly_offset
from src.workspace.prepare import Options, describe, prepare
from src.workspace.reader import read_table
from src.workspace.readiness import find_seasons
from src.workspace.store import Store, choose_columns

TODAY = date(2026, 12, 28)


def text(*cells):
    return pd.Series(cells, dtype="str")


@pytest.fixture
def run(tmp_path):
    """Write CSV text, then prepare it with suggested columns."""

    def _run(content, **options):
        path = tmp_path / "sales.csv"
        path.write_text(content, encoding="utf-8")
        table = read_table(path)
        return prepare(table, suggest_columns(table.frame), Options(**options), TODAY)

    return _run


def reasons(result):
    return {item["reason"]: item["rows"] for item in result.report["problems"]}


# Reading


def test_csv_keeps_codes_and_file_row_numbers(tmp_path):
    path = tmp_path / "a.csv"
    lines = ["\ufeffAcme Traders", "", "Date;SKU;Qty", "2026-01-01;00123;5", ""]
    lines.append("2026-01-02;00123;6;extra")
    path.write_text("\n".join(lines), encoding="utf-8")
    table = read_table(path)
    assert table.header_row == 3
    assert table.frame.columns.tolist() == ["Date", "SKU", "Qty"]
    assert table.frame["SKU"].tolist() == ["00123", "00123"]
    assert table.frame.index.tolist() == [4, 6]
    assert table.long_rows == [6]


def test_excel_and_csv_give_the_same_cells(tmp_path):
    book = Workbook()
    sheet = book.active
    sheet.append(["Date", "SKU", "Qty", "Price"])
    sheet.append([datetime(2026, 1, 5), 1001, 5.0, 12.5])
    sheet.append([datetime(2026, 1, 6), "A-2", None, 3])
    book.create_sheet("Notes")
    book.save(tmp_path / "a.xlsx")
    (tmp_path / "a.csv").write_text(
        "Date,SKU,Qty,Price\n2026-01-05,1001,5,12.5\n2026-01-06,A-2,,3\n", encoding="utf-8"
    )
    excel, plain = read_table(tmp_path / "a.xlsx"), read_table(tmp_path / "a.csv")
    pd.testing.assert_frame_equal(excel.frame, plain.frame)
    assert "Notes" in excel.notes[0]
    with pytest.raises(DataValidationError, match="No sheet called"):
        read_table(tmp_path / "a.xlsx", "Missing")


def test_unusable_files_explain_themselves(tmp_path):
    for name, content, message in [
        ("a.xls", b"x", "Save the file as .xlsx"),
        ("a.pdf", b"x", "Unsupported"),
        ("a.csv", b"", "empty"),
        ("b.csv", b"date,sku,qty\n", "no data rows"),
        ("c.csv", b"2026-01-01,A,5\n2026-01-02,A,6\n", "column names was found"),
        ("a.xlsx", b"not excel", "could not be opened"),
    ]:
        (tmp_path / name).write_bytes(content)
        with pytest.raises(DataValidationError, match=message):
            read_table(tmp_path / name)


def test_repeated_and_empty_column_names_stay_apart(tmp_path):
    (tmp_path / "a.csv").write_text("Qty,Qty,,SKU\n1,2,3,A\n", encoding="utf-8")
    columns = read_table(tmp_path / "a.csv").frame.columns.tolist()
    assert columns == ["Qty", "Qty (2)", "Column 3", "SKU"]


# Values


def test_numbers_accept_business_formats_and_refuse_doubtful_ones():
    cells = text("₹1,23,456.50", "Rs. 5", "(5)", "1,234", "5/-", "", "12,5", "1,2,345", "five")
    numbers, bad = values.to_numbers(cells)
    assert numbers[:5].tolist() == [123456.5, 5, -5, 1234, 5]
    assert numbers[5:].isna().all()
    assert bad.tolist() == [False] * 6 + [True] * 3


def test_date_order_is_proved_or_asked_never_guessed():
    assert values.date_order(text("03/04/2026", "25/04/2026")) == "dmy"
    assert values.date_order(text("03/04/2026", "04/25/2026")) == "mdy"
    assert values.date_order(text("2026-04-03", "3 Apr 2026")) is None
    for cells in (text("03/04/2026"), text("25/04/2026", "04/25/2026")):
        with pytest.raises(DataValidationError, match="dmy or mdy"):
            values.date_order(cells)


def test_a_time_after_the_date_does_not_hide_the_date_order():
    assert values.date_order(text("04/13/2026 10:30", "03/04/2026 11:00")) == "mdy"
    with pytest.raises(DataValidationError, match="day first or month first"):
        values.date_order(text("03/04/2026 11:00 AM"))


def test_dates_in_every_supported_style():
    cells = text("2026-04-03", "3/4/26", "03-Apr-2026", "2026-04-03 00:00:00", "31/02/2026", "")
    dates, bad = values.to_dates(cells, "dmy")
    assert dates[:4].eq(pd.Timestamp("2026-04-03")).all()
    assert bad.tolist() == [False] * 4 + [True, False]


# Columns


def test_columns_are_suggested_only_when_name_and_values_agree():
    frame = pd.DataFrame(
        {
            "Invoice Date": text("01/02/2026"),
            "Item Code": text("A"),
            "Item Name": text("Soap"),
            "Qty Sold": text("5"),
            "MRP": text("10"),
            "Amount": text("50"),
            "Price": text("cheap"),
        }
    )
    assert suggest_columns(frame) == {
        "date": "Invoice Date", "product": "Item Code", "units": "Qty Sold",
    }  # fmt: skip


def test_user_choice_wins_over_the_suggestion(tmp_path):
    (tmp_path / "a.csv").write_text("Date,SKU,Qty,Cases\n2026-01-01,A,5,1\n", encoding="utf-8")
    table = read_table(tmp_path / "a.csv")
    assert choose_columns(table, {"units": "Cases"})["units"] == "Cases"
    with pytest.raises(DataValidationError, match="Units sold"):
        prepare(table, choose_columns(table, {"units": ""}), today=TODAY)


# Cleaning


def test_unusable_rows_are_set_aside_with_their_row_number(run):
    result = run(
        "date,sku,store,qty\n2026-01-01,A,S1,5\n2026-02-30,A,S1,5\n2026-01-02,,S1,5\n"
        "2026-01-03,A,S1,\n2026-01-04,A,S1,-2\n2026-01-05,A,S1,x\n2027-01-01,A,S1,1\nTotal,,,99\n"
    )
    assert result.sales[["units", "units_source"]].values.tolist() == [[5, "observed"]]
    assert result.set_aside.index.tolist() == [3, 4, 5, 6, 7, 8, 9]
    assert result.set_aside.loc[5, "reason"].startswith("Units sold is empty")
    assert result.set_aside.loc[8, "reason"] == "Date is in the future"
    assert sum(reasons(result).values()) == result.report["rows"]["set_aside"] == 7


def test_missing_days_stay_missing_unless_the_user_says_zero(run):
    content = (
        "date,sku,store,qty\n2026-01-01,A,S1,5\n2026-01-04,A,S1,3\n"
        "2026-01-03,A,S1,\n2026-01-03,B,S1,0\n2026-01-06,B,S1,1\n"
    )
    kept = run(content)
    assert len(kept.sales) == 4 and (kept.sales["units_source"] == "observed").all()
    assert kept.gaps[["product", "periods"]].values.tolist() == [["A", 2], ["A", 2], ["B", 2]]
    assert kept.report["periods"] == {"expected": 10, "recorded": 4, "missing": 6}

    zero = run(content, missing_periods="zero")
    a = zero.sales[zero.sales["product"] == "A"]
    # 3 January had a row with an empty amount: unknown, so it must not turn into zero.
    assert a["date"].dt.day.tolist() == [1, 2, 4, 5, 6]
    assert a["units_source"].tolist() == [
        "observed", "assumed_zero", "observed", "assumed_zero", "assumed_zero",
    ]  # fmt: skip
    assert zero.sales["units"].sum() == kept.sales["units"].sum()


def test_unusual_cells_are_reported_instead_of_crashing(run):
    rows = ["2026-01-01,A,1", "9999-12-31,A,1", "0001-01-01,A,1", "2026-01-02,A,e5"]
    result = run("\n".join(["date,sku,qty", *rows]))
    assert result.report["rows"]["usable"] == 1
    assert reasons(result) == {"Date is not a real date": 2, "Units sold is not a number": 1}


def test_hindi_digits_are_read_as_numbers_and_dates(run):
    rows = ["date,sku,qty", "२०२६-०१-०१,दूध,१२", '१३/०१/२०२६,दूध,"१,२३४.५"']
    result = run("\n".join(rows))
    assert result.sales["date"].astype(str).tolist() == ["2026-01-01", "2026-01-13"]
    assert result.sales["units"].tolist() == [12, 1234.5]


def test_combined_rows_can_also_have_gaps_filled(run):
    text = "date,sku,qty\n2026-01-01,A,1\n2026-01-01,A,2\n2026-01-03,A,4"
    sales = run(text, repeated_rows="combine", missing_periods="zero").sales
    assert sales["units"].tolist() == [3, 0, 4] and sales["source_rows"].tolist() == [2, 0, 1]


def test_ids_are_joined_and_every_change_is_logged(run):
    result = run(
        "date,sku,store,qty\n2026-01-01,Soap 1,S1,5\n2026-01-02,Soap 1,S1,5\n"
        "2026-01-03,SOAP  1,s1,5\n2026-01-03,Soap-1,S1,5\n"
    )
    assert set(result.sales["product"]) == {"Soap 1", "Soap-1"}
    assert set(result.sales["store"]) == {"S1"}
    assert result.changes[["row", "field", "before", "after"]].values.tolist() == [
        [4, "product", "SOAP  1", "Soap 1"],
        [4, "store", "s1", "S1"],
    ]
    assert any("punctuation" in w["message"] for w in result.report["warnings"])


def test_repeated_rows_need_a_choice(run):
    content = (
        "date,sku,store,qty,price\n2026-01-01,A,S1,5,10\n2026-01-01,A,S1,5,10\n"
        "2026-01-01,A,S1,10,7\n2026-01-02,A,S1,1,10\n"
    )
    with pytest.raises(DataValidationError, match="combine"):
        run(content)
    combined = run(content, repeated_rows="combine")
    assert combined.sales["units"].tolist() == [20, 1]
    assert combined.sales["price"].tolist() == [8.5, 10]  # (5x10 + 5x10 + 10x7) / 20
    assert combined.sales["source_rows"].tolist() == [3, 1]
    aside = run(content, repeated_rows="set_aside")
    assert aside.sales["units"].tolist() == [1]
    assert sorted(reasons(aside).values()) == [1, 2]


def test_exact_copies_alone_need_no_choice(run):
    result = run("date,sku,store,qty\n2026-01-01,A,S1,5\n2026-01-01,A,S1,5\n")
    assert result.sales["units"].tolist() == [5]
    assert reasons(result) == {"Exact copy of an earlier row": 1}


def test_outliers_are_flagged_not_changed(run):
    days = pd.date_range("2026-01-01", periods=30).strftime("%Y-%m-%d")
    rows = [f"{day},A,S1,{500 if i == 20 else 4 + i % 3}" for i, day in enumerate(days)]
    content = "\n".join(["date,sku,store,qty", *rows])
    flagged = run(content)
    assert flagged.sales.loc[flagged.sales["is_outlier"], "units"].tolist() == [500]
    assert flagged.report["rows"]["usable"] == 30
    assert 500 not in run(content, outliers="set_aside").sales["units"].tolist()


def test_impossible_optional_values_are_emptied_but_the_sale_is_kept(run):
    result = run(
        "date,sku,store,qty,price,promo,closing stock,po date,delivery date\n"
        "2026-01-01,A,S1,5,0,yes,-3,2026-01-05,2026-01-02\n"
        "2026-01-02,A,S1,5,9.5,maybe,10,2026-01-01,2026-01-04\n"
    )
    first, second = result.sales.to_dict("records")
    assert first["units"] == 5 and first["promotion"]
    assert all(pd.isna(first[key]) for key in ("price", "on_hand", "delivery_date"))
    assert second["price"] == 9.5 and pd.isna(second["promotion"])
    assert result.changes["field"].value_counts().to_dict() == {
        "price": 1, "on_hand": 1, "delivery_date": 1, "promotion": 1,
    }  # fmt: skip


def test_file_without_a_store_column_becomes_one_store(run):
    result = run("date,sku,qty\n2026-01-01,A,5\n")
    assert result.sales["store"].tolist() == ["MAIN"]
    assert any("no store column" in step for step in result.report["steps"])


@pytest.mark.parametrize(
    ("dates", "frequency"),
    [
        (pd.date_range("2025-11-01", periods=9), "daily"),
        (pd.date_range("2025-12-04", periods=9, freq="7D"), "weekly"),
        (pd.date_range("2025-10-01", periods=6, freq="MS"), "month_start"),
        (pd.date_range("2025-10-31", periods=6, freq="ME"), "month_end"),
    ],
)
def test_periods_convert_back_to_the_same_dates(dates, frequency):
    dates = pd.Series(dates)
    assert find_frequency(dates) == frequency
    periods = to_period(dates, frequency)
    assert (periods.diff().dropna() == 1).all()
    back = to_date(periods, frequency, weekly_offset(dates))
    assert back.tolist() == dates.tolist()


def test_a_perfect_file_scores_100_and_any_problem_scores_less(run):
    days = pd.date_range("2025-01-01", periods=400).strftime("%Y-%m-%d")
    good = "\n".join(["date,sku,store,qty", *(f"{day},A,S1,5" for day in days)])
    clean = run(good).report
    assert clean["quality"]["score"] == 100 and clean["warnings"] == []
    assert run(good + "\n2026-02-05,A,S1,").report["quality"]["score"] == 99


# Ready for forecasting


def daily(days, units=lambda i: 5 + i % 3, products=("A",)):
    """CSV text with one row per day and product."""
    dates = pd.date_range("2025-01-06", periods=days).strftime("%Y-%m-%d")
    rows = [f"{day},{p},S1,{units(i)}" for p in products for i, day in enumerate(dates)]
    return "\n".join(["date,sku,store,qty", *rows])


def statuses(result):
    return {c["name"]: c["status"] for c in result.report["readiness"]["checks"]}


def test_enough_clean_history_is_ready_and_short_history_is_not(run):
    assert run(daily(60)).report["readiness"]["ready"]
    short = run(daily(59))
    assert not short.report["readiness"]["ready"]
    assert statuses(short)["Length of history"] == "fail"


def test_file_with_only_sold_days_fails_until_the_user_explains_the_gaps(run):
    lines = daily(90).split("\n")
    content = "\n".join([lines[0], *lines[1::3], lines[-1]])
    asked = run(content)
    assert statuses(asked)["Missing periods"] == "fail"
    assert "nothing was sold" in asked.report["readiness"]["checks"][2]["detail"]
    assert run(content, missing_periods="zero").report["readiness"]["ready"]


def test_mostly_unusable_files_fail_but_exact_copies_do_no_harm(run):
    content = daily(90)
    rows = content.split("\n")[1:]
    assert statuses(run("\n".join([content, *rows])))["Usable rows"] == "pass"
    broken = "\n".join(row.rsplit(",", 1)[0] + ",-1" for row in rows + rows)
    assert statuses(run(content + "\n" + broken))["Usable rows"] == "fail"


def test_each_product_is_judged_on_its_own_history(run):
    new = "\n".join(daily(90, products=("B",)).split("\n")[-10:])
    never = "\n".join(daily(90, lambda i: 0, products=("C",)).split("\n")[1:])
    result = run("\n".join([daily(90), new, never]))
    assert dict(zip(result.series["product"], result.series["status"], strict=True)) == {
        "A": "Ready",
        "B": "Not enough history",
        "C": "Never sold",
    }
    assert statuses(result)["Products ready"] == "warn"
    assert result.report["readiness"]["ready"]


# Seasons


def noisy(days, factor, seed=0):
    dates = pd.date_range("2023-01-01", periods=days)
    noise = np.random.default_rng(seed).normal(1, 0.1, days)
    return pd.DataFrame(
        {
            "date": dates,
            "product": "A",
            "store": "S",
            "units": 100 * factor(dates) * noise,
            "is_outlier": False,
        }
    )


def test_weekly_and_yearly_patterns_are_found_with_their_peak():
    def factor(dates):
        busy_month = np.where(dates.month == 10, 1.6, 1.0)
        return np.where(dates.day_of_week == 5, 1.5, 1.0) * busy_month * np.linspace(1, 2, 1200)

    seasons = find_seasons(noisy(1200, factor), "daily")
    assert seasons["weekly"]["status"] == seasons["yearly"]["status"] == "found"
    assert seasons["weekly"]["highest"] == "Saturday"
    assert seasons["yearly"]["highest"] == "October"


def test_noise_and_trend_are_rarely_called_a_season():
    statuses = []
    for seed in range(20):
        seasons = find_seasons(noisy(1200, lambda d: np.linspace(1, 3, len(d)), seed), "daily")
        statuses += [season["status"] for season in seasons.values()]
    assert statuses.count("found") <= 2 and statuses.count("not found") >= 34


def test_demand_that_rises_and_falls_does_not_hide_a_season():
    def factor(dates):
        years = np.arange(len(dates)) / 365.25
        season = 1 + 0.15 * np.sin(2 * np.pi * (years - 0.3))
        return season * np.exp(0.5 * np.sin(2 * np.pi * years / 5))

    assert find_seasons(noisy(1826, factor), "daily")["yearly"]["status"] == "found"


def test_seasons_need_enough_history():
    seasons = find_seasons(noisy(40, lambda d: np.where(d.day_of_week == 5, 2, 1)), "daily")
    assert {s["status"] for s in seasons.values()} == {"not enough history"}
    weekly = noisy(1096, lambda d: np.ones(len(d))).iloc[::7]
    assert find_seasons(weekly, "weekly")["weekly"]["status"] == "not applicable"


def test_missing_rows_do_not_look_like_a_season():
    big = noisy(200, lambda d: np.ones(len(d)))
    small = big.assign(product="B", units=big["units"] / 50)
    big = big[big["date"].dt.day_of_week != 6]  # the large product has no Sunday records
    seasons = find_seasons(pd.concat([big, small], ignore_index=True), "daily")
    assert seasons["weekly"]["status"] == "not found"


# Saved versions


@pytest.fixture
def store(tmp_path):
    store = Store(tmp_path / "workspace")
    yield store
    store.close()


@pytest.fixture
def shop(tmp_path):
    path = tmp_path / "shop.csv"
    path.write_text(daily(90), encoding="utf-8")
    return path


def test_every_new_file_becomes_a_version_and_old_ones_stay(store, shop):
    first, created = store.add("My Shop", shop, "business")
    assert created and first.number == 1 and first.ready
    before = store.sales(first)
    shop.write_text(daily(100), encoding="utf-8")
    second, created = store.add("my  shop", shop)
    assert created and second.number == 2
    assert [d.name for d in store.datasets()] == ["My Shop"]
    pd.testing.assert_frame_equal(store.sales(store.version("My Shop", 1)), before)
    assert store.version("My Shop").number == 2
    assert len(store.sales(second)) == 100
    assert second.report["source"]["label"] == "business"


def test_same_file_is_saved_again_only_when_read_differently(store, shop):
    first, _ = store.add("Shop", shop, "demo")
    again, created = store.add("Shop", shop)
    assert not created and again.id == first.id
    other, created = store.add("Shop", shop, options=Options(outliers="set_aside"))
    assert created and other.number == 2
    assert len(list(store.files.iterdir())) == 2


def test_original_is_kept_and_the_users_file_is_untouched(store, shop):
    before = sha256(shop)
    version, _ = store.add("Shop", shop, "business")
    assert sha256(shop) == before == version.file_sha256
    assert sha256(store.files / version.folder / "original.csv") == before


def test_failed_file_leaves_nothing_behind(store, shop):
    shop.write_text("date,sku,qty\n2026-01-01,A,-1\n", encoding="utf-8")
    with pytest.raises(DataValidationError, match="No usable rows"):
        store.add("Shop", shop, "business")
    assert store.datasets() == [] and list(store.files.iterdir()) == []


def test_source_label_is_required_and_cannot_be_mixed(store, shop):
    with pytest.raises(DataValidationError, match="is new"):
        store.add("Shop", shop)
    store.add("Shop", shop, "business")
    with pytest.raises(DataValidationError, match="labelled business"):
        store.add("Shop", shop, "demo")


def test_models_only_get_data_that_passed(store, shop):
    shop.write_text(
        daily(90, products=("001", "NA-1")) + "\n2025-04-05,NEW,S1,4\n", encoding="utf-8"
    )
    version, _ = store.add("Shop", shop, "business")
    training = store.training_sales(version)
    assert set(training["product"]) == {"001", "NA-1"} and len(training) == 180
    assert "NEW" in set(store.sales(version)["product"])
    shop.write_text(daily(20), encoding="utf-8")
    failed, _ = store.add("Shop", shop)  # saved, so the user can see what is wrong
    with pytest.raises(DataValidationError, match="Not ready.*20 days"):
        store.training_sales(failed)


def test_versions_survive_reopening(store, shop, tmp_path):
    store.add("Shop", shop, "business")
    reopened = Store(tmp_path / "workspace")
    assert reopened.version("shop").report == store.version("Shop").report
    reopened.close()


def test_commands_save_and_list(tmp_path, monkeypatch, capsys):
    for module in ("prepare_sales", "datasets"):
        monkeypatch.setattr(f"scripts.{module}.WORKSPACE", tmp_path / "ws")
    source = tmp_path / "दुकान.csv"
    source.write_text("Date,SKU,Qty\n2026-01-01,साबुन,5\n2026-01-02,साबुन,\n", encoding="utf-8")
    assert show_datasets([]) == 0 and "No datasets" in capsys.readouterr().out
    assert not (tmp_path / "ws").exists()
    assert main([str(source), "--preview"]) == 0
    assert not (tmp_path / "ws").exists()
    assert main([str(source)]) == 1 and "is new" in capsys.readouterr().err
    assert main([str(source), "--source", "business"]) == 0
    assert "version 1" in capsys.readouterr().out
    assert main([str(source)]) == 0 and "Nothing new" in capsys.readouterr().out
    assert main([str(source), "--map", "units=Nope"]) == 1 and "Nope" in capsys.readouterr().err
    assert show_datasets([]) == 0 and "दुकान" in capsys.readouterr().out
    assert show_datasets(["दुकान"]) == 0 and "not ready" in capsys.readouterr().out
    assert show_datasets(["दुकान", "--version", "1"]) == 0
    assert "Ready for forecasting: NO" in capsys.readouterr().out
    assert show_datasets(["दुकान", "--version", "9"]) == 1
    folder = next((tmp_path / "ws" / "files").iterdir())
    names = {"original.csv", "sales.parquet", "report.json", "report.md"}
    names |= {"set_aside.csv", "changes.csv", "gaps.csv", "series.csv"}
    assert {path.name for path in folder.iterdir()} == names
    report = json.loads((folder / "report.json").read_text(encoding="utf-8"))
    assert report["source"]["sha256"] == sha256(source)


def test_report_reads_as_plain_text(run):
    report = run("date,sku,qty\n2026-01-01,A,5\n2026-01-03,A,\n2026-01-04,A,2\n").report
    words = describe(report)
    assert "Usable rows: 2 of 3" in words
    assert "Missing days: 2 of 4" in words

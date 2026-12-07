"""Regression tests for release-readiness issues found in the audit."""
import csv

from openpyxl import load_workbook
import pandas as pd
import pytest

from main import Layout, export_xlsx, main, staged_output, write_csv
from src.data_cleaning import clean_data
from src.data_profiling import profile_data
from test_cleaning import sample


def test_formula_like_text_remains_literal(tmp_path):
    frame = pd.DataFrame({"note": [" =1+1", "@example", "ordinary"], "value": [-5, 0, 1]})
    csv_path, book_path = tmp_path / "sheet.csv", tmp_path / "sheet.xlsx"
    write_csv(frame, csv_path)
    export_xlsx(frame, book_path)
    with csv_path.open(newline="", encoding="utf-8") as stream:
        rows = list(csv.DictReader(stream))
    assert [row["note"] for row in rows] == ["' =1+1", "'@example", "ordinary"]
    assert rows[0]["value"] == "-5"
    book = load_workbook(book_path, read_only=True)
    try:
        cell = next(book.active.iter_rows(min_row=2, max_row=2))[1]
        assert (cell.data_type, cell.value) == ("s", " =1+1")
    finally:
        book.close()


def test_interrupted_write_preserves_previous_output(tmp_path):
    target = tmp_path / "output.csv"
    target.write_bytes(b"previous")
    with pytest.raises(OSError, match="interrupted"):
        with staged_output(target) as staged:
            staged.write_bytes(b"partial")
            raise OSError("interrupted")
    assert target.read_bytes() == b"previous"
    assert list(tmp_path.iterdir()) == [target]


def test_path_escape_and_unwritable_destination(tmp_path):
    root = tmp_path / "results"
    with pytest.raises(ValueError, match="leaves the output root"):
        Layout(root).file("..", "outside.csv")
    root.write_bytes(b"occupied")
    assert main(["--output-dir", str(root)]) == 1
    assert root.read_bytes() == b"occupied"


def test_input_output_collision_preserves_source(tmp_path):
    target = Layout(tmp_path).file("data/cleaned", "cleaned_logistics.csv")
    target.write_bytes(b"raw")
    with pytest.raises(SystemExit) as error:
        main(["--input", str(target), "--output-dir", str(tmp_path)])
    assert error.value.code == 2
    assert target.read_bytes() == b"raw"


@pytest.mark.parametrize("quantity", ["-1", "Infinity", "1e30", "not numeric"])
def test_invalid_quantities_are_quarantined_once(quantity):
    raw = sample()
    raw.loc[2, "Order Item Quantity"] = quantity
    raw.loc[2, "shipping date (DateOrders)"] = "1/1/2017 8:00"
    result = clean_data(raw)
    excluded = result.rejected.set_index("source_record")
    assert not excluded.index.duplicated().any()
    assert set(excluded.loc[2, "rule_ids"].split("|")) == {
        "shipping_before_order", "invalid_order_item_quantity"
    }


def test_extreme_dates_do_not_overflow_or_leak_unrecognized_values():
    raw = sample()
    raw.loc[2, "order date (DateOrders)"] = "1/1/9999 5:45"
    raw.loc[3, "order date (DateOrders)"] = "private@example.test"
    raw.loc[3, "Delivery Status"] = "private@example.test"
    report = profile_data(raw)
    assert "private@example.test" not in str(report)
    assert "<unrecognized>" in str(report)
    assert len(clean_data(raw).rejected) == 3


def test_missing_schema_and_all_null_optional_columns():
    frame = sample().drop(columns="Order Id")
    with pytest.raises(ValueError, match="Missing required DataCo columns"):
        clean_data(frame)
    frame = sample()
    frame["Benefit per order"] = pd.NA
    assert clean_data(frame).data["benefit_per_order"].isna().all()


def test_unicode_and_all_exact_copies():
    frame = sample().iloc[[0, 0, 0]].copy()
    frame.index = [2, 3, 4]
    frame["Customer Segment"] = "Comércio 日本"
    result = clean_data(frame)
    assert result.data["customer_segment"].tolist() == ["Comércio 日本"]
    assert result.rejected["rule_ids"].tolist() == ["exact_duplicate", "exact_duplicate"]

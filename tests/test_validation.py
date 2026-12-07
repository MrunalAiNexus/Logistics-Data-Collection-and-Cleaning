"""Validate data rules and smoke-test the staged workflow."""
import csv
import hashlib
import json

import pandas as pd
from docx import Document
from openpyxl import load_workbook

from main import Layout, cleaned_path, run
from src.data_cleaning import clean_data, column_mapping
from src.data_validation import validate_data
from test_cleaning import sample


def test_validation_separates_failures_and_inapplicability():
    """Chronology defects fail, absent receipt data is inapplicable, and clean keys pass."""
    raw = sample()
    outcomes = {rule["rule_id"]: rule for rule in validate_data(
        raw.rename(columns=column_mapping(raw)), integrity=True)}
    assert outcomes["CHRONOLOGY"]["records_failed"] == 1
    assert outcomes["RECEIPT_DURATION"]["status"] == "not_applicable"
    cleaned = validate_data(clean_data(raw).data, integrity=True)
    assert all(rule["status"] != "failed" for rule in cleaned if rule["severity"] == "Critical")


def test_required_schema_and_integrity_fail_explicitly():
    """Missing columns and an unverifiable source status appear in Critical results."""
    outcomes = {rule["rule_id"]: rule for rule in validate_data(pd.DataFrame(), integrity=False)}
    assert outcomes["SCHEMA"]["status"] == "failed"
    assert outcomes["INTEGRITY"]["records_failed"] == 1


def test_complete_pipeline_writes_and_reopens_artifacts(tmp_path, monkeypatch):
    """Every stage publishes readable output and accounts for a malformed source row."""
    source = tmp_path / "source.csv"
    dictionary = tmp_path / "dictionary.csv"
    dictionary.write_bytes(b"FIELDS,DESCRIPTION\nOrder Id,Synthetic order identifier\n")
    monkeypatch.setattr("main.DICTIONARY", dictionary)
    monkeypatch.setattr("main.DICTIONARY_SHA", hashlib.sha256(dictionary.read_bytes()).hexdigest())
    sample().to_csv(source, index=False)
    with source.open("a", encoding="utf-8") as stream:
        stream.write("bad-width\n")
    prior = source.read_bytes()
    layout = Layout(tmp_path / "result")

    run("profile", source, layout)
    run("clean", source, layout)
    first_csv = cleaned_path(layout).read_bytes()
    run("validate", source, layout)
    run("visualize", source, layout)
    run("report", source, layout)
    assert source.read_bytes() == prior
    with cleaned_path(layout).open(newline="", encoding="utf-8") as stream:
        assert [row["order_id"] for row in csv.DictReader(stream)] == ["001", "001"]
    book = load_workbook(layout.file("data/cleaned", "cleaned_logistics.xlsx"), read_only=True)
    try:
        rows = list(book.active.values)
        assert rows[1][rows[0].index("order_id")] == "001"
    finally:
        book.close()
    metadata = json.loads(layout.metric("run_metadata.json").read_text(encoding="utf-8"))
    assert metadata["source_rows"] == metadata["cleaned_rows"] + metadata["rejected_rows"] == 4
    assert metadata["malformed_records"] == 1
    with layout.file("data/rejected", "rejected_records.csv").open(newline="", encoding="utf-8") as stream:
        exclusions = list(csv.DictReader(stream))
    assert [row["source_record"] for row in exclusions] == ["4", "5"]
    assert exclusions[1]["rule_ids"] == "width_mismatch"
    report = Document(layout.file("docs", "Week_1_Logistics_Data_Collection_and_Cleaning_Report.docx"))
    assert any(p.text == "Software Testing" for p in report.paragraphs)
    assert len(report.inline_shapes) >= 9
    run("clean", source, layout)
    assert cleaned_path(layout).read_bytes() == first_csv

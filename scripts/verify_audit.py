"""Independently verify DataCo outputs without importing pipeline rules or metrics code."""
import argparse
from collections import Counter
import csv
from datetime import datetime
import hashlib
import json
import math
from pathlib import Path
from statistics import quantiles
from zipfile import ZipFile

from docx import Document
from openpyxl import load_workbook
from PIL import Image

RAW_SHA = "fa6d022ed437155e1a2f0378710602848703c8a7f203f7ff5d77805bf8480aa6"
DICT_SHA = "9828e34669bd6d77e3b4463364cc44a5d52446b5e246fc258758cfe592566c4b"
DATES = ("order_date", "shipping_date")
CATEGORIES = {
    "delivery_status": {"advance shipping", "late delivery", "shipping canceled", "shipping on time"},
    "shipping_mode": {"first class", "same day", "second class", "standard class"},
}
SIGNED = {"benefit_per_order", "order_item_profit_ratio", "order_profit_per_order"}
WHOLE = {"order_item_quantity", "days_for_shipping_real", "days_for_shipment_scheduled"}
BINARY = {"late_delivery_risk", "product_status"}
MEASURES = SIGNED | WHOLE | BINARY | {
    "sales_per_customer", "order_item_discount", "order_item_discount_rate", "order_item_product_price",
    "sales", "order_item_total", "product_price",
}
PRIVATE = {"customer email", "customer fname", "customer lname", "customer password", "customer street",
           "customer id", "order customer id", "customer zipcode", "latitude", "longitude",
           "customer city", "customer state", "customer country", "order city", "order zipcode", "product image"}


def checksum(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def parsed_number(name: str, text: str) -> float:
    number = float({"True": "1", "False": "0"}.get(text, text) if name in BINARY else text)
    if not math.isfinite(number) or (name not in SIGNED and number < 0):
        raise ValueError("Invalid numerical domain")
    if name in WHOLE and (not number.is_integer() or number >= 2**63):
        raise ValueError("Invalid whole measurement")
    if ((name == "order_item_quantity" and number == 0)
        or (name in BINARY and number not in (0, 1))
        or (name == "order_item_discount_rate" and number > 1)):
        raise ValueError("Invalid bounded measurement")
    return number


def calculate(path: Path, encoding: str, field_map: dict, eligible: set[str], date_format: str) -> dict:
    """Calculate aggregates directly from CSV cells using Python standard library rules."""
    duplicates, missing, invalid, failed, evaluated = 0, Counter(), Counter(), Counter(), Counter()
    measures = {name: [] for name in MEASURES & eligible}
    seen, orders, items = set(), Counter(), Counter()
    records = 0
    with path.open(encoding=encoding, newline="") as stream:
        incoming = csv.reader(stream, strict=True)
        headers = next(incoming)
        indexes = {field_map.get(header, header): pos for pos, header in enumerate(headers)}
        fields = {name: indexes[name] for name in sorted(eligible)}
        source_index = indexes.get("source_record")
        for row in incoming:
            assert len(row) == len(headers), "Unexpected CSV width"
            records += 1
            cells = row if source_index is None else row[:source_index] + row[source_index + 1:]
            fingerprint = hashlib.sha256(json.dumps(cells, ensure_ascii=False).encode()).digest()
            duplicates += fingerprint in seen
            seen.add(fingerprint)
            for name, position in fields.items():
                text = row[position].strip()
                if not text:
                    missing[name] += 1
            for key, counter in (("order_id", orders), ("order_item_id", items)):
                text = row[fields[key]].strip()
                counter[text] += 1
                evaluated[key] += 1
                failed[key] += not (text.isascii() and text.isdigit())
            timestamps = []
            for name in DATES:
                text = row[fields[name]].strip()
                evaluated[name] += 1
                stamp = None
                if text:
                    try:
                        stamp = datetime.strptime(text, date_format)
                    except ValueError:
                        invalid["dates"] += 1
                failed[name] += stamp is None
                timestamps.append(stamp)
            if all(stamp is not None for stamp in timestamps):
                evaluated["chronology"] += 1
                failed["chronology"] += timestamps[1] < timestamps[0]
            for name, accepted in CATEGORIES.items():
                original = row[fields[name]]
                text = original.strip()
                invalid["categories"] += bool(text) and (text.casefold() not in accepted or text != original
                    or text not in {"Advance shipping", "Late delivery", "Shipping canceled", "Shipping on time",
                                    "First Class", "Same Day", "Second Class", "Standard Class"})
                evaluated[name] += 1
                failed[name] += text.casefold() not in accepted
            for name, values in measures.items():
                text = row[fields[name]].strip()
                if text or name == "order_item_quantity":
                    evaluated[name] += 1
                    try:
                        values.append(parsed_number(name, text))
                    except ValueError:
                        failed[name] += 1
                        invalid["numeric"] += bool(text)
    evaluated["item_key"] = sum(count for text, count in items.items() if text)
    failed["item_key"] = sum(count for text, count in items.items() if text and count > 1)
    evaluated["exact_duplicates"], failed["exact_duplicates"] = records, duplicates
    iqr = {}
    for name, values in measures.items():
        if len(values) >= 4:
            q1, _, q3 = quantiles(values, n=4, method="inclusive")
            low, high = q1 - 1.5 * (q3 - q1), q3 + 1.5 * (q3 - q1)
            iqr[name] = {"iqr_lower": low, "iqr_upper": high,
                         "iqr_count": sum(n < low or n > high for n in values)}
    return {"records": records, "columns": len(headers), "missing": dict(missing),
            "duplicates": duplicates, "invalid": invalid, "iqr": iqr,
            "evaluated": evaluated, "failed": failed,
            "repeated_orders": sum(count > 1 for count in orders.values())}


def verify(project: Path, first: Path, second: Path) -> dict:
    """Verify two delivered runs and summarize independently checked claims."""
    def metric(root, name):
        return json.loads((root / "outputs/metrics" / name).read_text(encoding="utf-8"))

    raw_file = project / "data/raw/DataCoSupplyChainDataset.csv"
    dictionary = project / "data/raw/DescriptionDataCoSupplyChain.csv"
    assert checksum(raw_file) == RAW_SHA and checksum(dictionary) == DICT_SHA
    with dictionary.open(encoding="utf-8-sig", newline="") as stream:
        assert len(list(csv.DictReader(stream))) == 52
    cleaned = first / "data/cleaned/cleaned_logistics.csv"
    metadata = metric(first, "run_metadata.json")
    mapping = metadata["column_mapping"]
    clean_profile = metric(first, "cleaned_data_profile.json")
    raw_profile = metric(first, "raw_data_profile.json")
    fields = {field["standardized"] for field in clean_profile["columns"]}
    assert not {value for key, value in mapping.items() if key.strip().casefold() in PRIVATE} & fields
    before = calculate(raw_file, "cp1252", mapping, fields, "%m/%d/%Y %H:%M")
    after = calculate(cleaned, "utf-8", {}, fields, "%Y-%m-%d %H:%M:%S")
    assert (before["records"], before["columns"]) == (180519, 53)
    assert (after["records"], after["columns"]) == (metadata["cleaned_rows"], len(fields) + 1)
    assert before["repeated_orders"] == metadata["business_keys"]["repeated_order_ids"]
    comparison = {item["metric"]: item for item in metric(first, "quality_comparison.json")}
    independently_verified = {}
    common = before["evaluated"].keys() & after["evaluated"].keys()
    common = {rule for rule in common if before["evaluated"][rule] and after["evaluated"][rule]}
    for label, stage, profile, rule_file in (("before", before, raw_profile, "raw_validation.json"),
                                            ("after", after, clean_profile, "validation_report.json")):
        rows = stage["records"]
        count = sum(stage["missing"].values())
        denominator = rows * len(fields)
        evaluations = sum(stage["evaluated"][rule] for rule in common)
        failures = sum(stage["failed"][rule] for rule in common)
        metrics = {
            "Total records": rows, "Missing values": count, "Exact duplicates": stage["duplicates"],
            "Invalid dates": stage["invalid"]["dates"], "Invalid numerical values": stage["invalid"]["numeric"],
            "Inconsistent categories": stage["invalid"]["categories"], "Chronology violations": stage["failed"]["chronology"],
            "Completeness (%)": round(100 * (1 - count / denominator), 6),
            "Uniqueness (%)": round(100 * (1 - stage["duplicates"] / rows), 6),
            "Validation pass rate (%)": round(100 * (1 - failures / evaluations), 6),
            "Eligible cells": denominator, "Business rule evaluations": evaluations,
        }
        independently_verified[label] = metrics
        for key, value in metrics.items():
            assert math.isclose(value, comparison[key][label], abs_tol=1e-6), (key, label)
        for rule in metric(first, rule_file):
            key = rule["rule_id"].lower()
            if key in stage["evaluated"]:
                assert rule["records_evaluated"] == stage["evaluated"][key], key
                assert rule["records_failed"] == stage["failed"][key], key
        for column in profile["columns"]:
            name = column["standardized"]
            if name not in fields:
                continue
            expected = stage["missing"].get(name, 0)
            assert column["missing"] == expected, name
            assert math.isclose(column["missing_pct"], 100 * expected / rows, abs_tol=1e-8), name
            for key, value in stage["iqr"].get(name, {}).items():
                assert math.isclose(column["outliers"][key], value, abs_tol=1e-6), (name, key)
    for key, values in comparison.items():
        assert math.isclose(values["change"], values["after"] - values["before"], abs_tol=1e-6), key

    def ledger(root):
        with (root / "data/rejected/rejected_records.csv").open(encoding="utf-8", newline="") as stream:
            records = list(csv.DictReader(stream))
        ids = {row["source_record"] for row in records}
        assert len(ids) == len(records)
        return {row["source_record"]: row["rule_ids"] for row in records}

    rejections = ledger(first)
    assert len(rejections) + after["records"] == before["records"]
    assert rejections == ledger(second)
    assert checksum(cleaned) == checksum(second / "data/cleaned/cleaned_logistics.csv")
    for name in ("raw_data_profile.json", "cleaned_data_profile.json", "validation_report.json", "quality_comparison.json"):
        assert metric(first, name) == metric(second, name), name

    for root in (first, second):
        book_path = root / "data/cleaned/cleaned_logistics.xlsx"
        workbook = load_workbook(book_path, read_only=True)
        try:
            iterator = workbook.active.iter_rows()
            names = [cell.value for cell in next(iterator)]
            first_values = next(iterator)
            assert first_values[names.index("order_item_id")].data_type == "s"
        finally:
            workbook.close()
        with ZipFile(book_path) as zipfile, zipfile.open("xl/worksheets/sheet1.xml") as sheet:
            tail, count, digest = b"", 0, hashlib.sha256()
            while block := sheet.read(1024 * 1024):
                digest.update(block)
                data = tail + block
                count += data.count(b"<row ")
                tail = data[-4:]
            assert count - 1 == after["records"]
            if root == first:
                worksheet_digest = digest.hexdigest()
            else:
                assert digest.hexdigest() == worksheet_digest
        charts = list((root / "outputs/charts").glob("*.png"))
        assert len(charts) == 11
        for path in charts:
            with Image.open(path) as image:
                assert image.format == "PNG" and abs(image.info["dpi"][0] - 300) < 1
                image.verify()
        draft = Document(root / "docs/Week_1_Logistics_Data_Collection_and_Cleaning_Report.docx")
        assert len(draft.inline_shapes) == len(charts)
        for key, values in comparison.items():
            assert any([cell.text for cell in row.cells[:3]] == [key, str(values["before"]), str(values["after"])]
                       for table in draft.tables for row in table.rows), key
    assert checksum(raw_file) == RAW_SHA and checksum(dictionary) == DICT_SHA
    return {"metrics": independently_verified, "source_columns": before["columns"],
            "cleaned_columns": after["columns"], "rejections": len(rejections),
            "raw_sha256": RAW_SHA, "dictionary_sha256": DICT_SHA,
            "csv_and_xlsx_reproducible": True, "charts_per_run": 11}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("first", type=Path)
    parser.add_argument("second", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = verify(Path(__file__).resolve().parents[1], args.first, args.second)
    args.output.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print("Independent checks passed for both runs.")

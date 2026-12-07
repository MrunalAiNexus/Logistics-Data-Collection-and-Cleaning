"""Run the DataCo data collection, cleaning, and quality assessment workflow."""
import argparse
import json
import logging
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from tempfile import NamedTemporaryFile
from time import perf_counter

import pandas as pd
from openpyxl import Workbook
from openpyxl.cell import WriteOnlyCell

import config
from src.artifacts import staged_output
from src.data_cleaning import DATE_FIELDS, IDS, ROW, clean_data, column_mapping
from src.data_collection import IngestionError, sha256_file, stream_dataset
from src.data_profiling import profile_data
from src.data_validation import validate_data

STAGES = ("all", "profile", "clean", "validate", "visualize", "report")
DICTIONARY = config.RAW_DIR / "DescriptionDataCoSupplyChain.csv"
DICTIONARY_SHA = "9828e34669bd6d77e3b4463364cc44a5d52446b5e246fc258758cfe592566c4b"
LOG = logging.getLogger("logistics.pipeline")
LOG.setLevel(logging.INFO)


class Layout:
    """Resolve output paths within a project or custom output root."""

    def __init__(self, root: Path):
        self.root = root.resolve()

    def file(self, directory: str, filename: str) -> Path:
        path = self.root / directory / filename
        if not path.resolve().is_relative_to(self.root) or path.resolve().is_relative_to(config.RAW_DIR.resolve()):
            raise ValueError("Output path leaves the output root or enters the raw dataset directory.")
        if path.exists() and path.stat().st_nlink > 1:
            raise ValueError("Output files must not be hard-linked.")
        path.parent.mkdir(parents=True, exist_ok=True)
        return path

    def metric(self, filename: str) -> Path:
        return self.file("outputs/metrics", filename)


def write_json(path: Path, value) -> None:
    """Publish a complete JSON document."""
    with staged_output(path) as staged:
        staged.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")


def spreadsheet_text(value):
    """Neutralize formula-leading text while retaining numeric cells."""
    if isinstance(value, str) and (value.startswith(("\t", "\r", "\n"))
                                   or value.lstrip().startswith(("=", "+", "-", "@", "＝", "＋", "－", "＠"))):
        return "'" + value
    return value


def write_csv(frame: pd.DataFrame, path: Path, *, index=False) -> None:
    """Write spreadsheet-safe text to a complete replacement CSV."""
    safe = frame.copy(deep=False)
    for name in safe.select_dtypes(include=["object", "string", "category"]):
        safe[name] = safe[name].map(spreadsheet_text)
    safe.columns = [spreadsheet_text(name) for name in safe.columns]
    with staged_output(path) as staged:
        safe.to_csv(staged, index=index, date_format="%Y-%m-%d %H:%M:%S")


def read_json(path: Path):
    """Load a required artifact."""
    if not path.is_file():
        raise ValueError(f"Missing prerequisite artifact {path.name}. Run the preceding stage.")
    return json.loads(path.read_text(encoding="utf-8"))


def load_input(path: Path) -> tuple[pd.DataFrame, object]:
    """Reuse verified streaming ingestion and materialize typed text batches."""
    batches = []
    positions = []
    batch = []
    with stream_dataset(path, logger=LOG) as (summary, rows):
        for row in rows:
            batch.append(row)
            positions.append(summary.source_record)
            if len(batch) == 8192:
                batches.append(pd.DataFrame(batch, columns=summary.columns, dtype="string"))
                batch.clear()
        if batch:
            batches.append(pd.DataFrame(batch, columns=summary.columns, dtype="string"))
    result = pd.concat(batches, ignore_index=True)
    result.index = pd.Index(positions, name=ROW)
    return result, summary


def dictionary_mapping() -> dict[str, str]:
    """Read the verified companion definitions with their original field names."""
    if sha256_file(DICTIONARY) != DICTIONARY_SHA:
        raise IngestionError("The companion field dictionary SHA-256 differs from its verified digest.")
    with stream_dataset(DICTIONARY, logger=LOG) as (_, rows):
        return {name.strip().casefold(): description for name, description in rows}


def write_dictionary(layout: Layout, profile: dict, definitions: dict[str, str]) -> None:
    """Record publisher descriptions, privacy exclusions, and target field types."""
    from src.data_cleaning import CATEGORIES, NUMERIC, REQUIRED, UNKNOWN_FIELDS
    lines = ["# Data dictionary", "", "DataCo v5 source fields and the cleaned export schema.", "",
             "| Source field | Standardized name | Export type | Required | Published definition |",
             "| --- | --- | --- | --- | --- |"]
    for column in profile["columns"]:
        name = column["column"]
        target = column["standardized"]
        definition = definitions.get(name.strip().casefold(), "Undocumented by the publisher.")
        definition = " ".join(definition.split()).replace("|", r"\|")
        dtype = "Excluded for privacy" if column["private"] else "Text"
        if target in DATE_FIELDS:
            dtype = "Timezone-unspecified timestamp"
        elif target in {"late_delivery_risk", "product_status"}:
            dtype = "Boolean"
        elif target in {"order_item_quantity", "days_for_shipping_real", "days_for_shipment_scheduled"}:
            dtype = "Nullable integer"
        elif target in NUMERIC:
            dtype = "Nullable number"
        elif target in CATEGORIES or target in UNKNOWN_FIELDS:
            dtype = "Category"
        lines.append(f"| {name} | {target} | {dtype} | {'Yes' if target in REQUIRED else 'No'} | {definition} |")
    lines += ["", "`source_record` is the one-based input record ordinal including the header.",
              "Required identifiers retain leading zeros. Dates preserve publisher wall-clock time."]
    layout.file("docs", "data_dictionary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def export_xlsx(frame: pd.DataFrame, path: Path) -> None:
    """Write rows with native Excel types and force all text values to literal strings."""
    workbook = Workbook(write_only=True)
    sheet = workbook.create_sheet("Cleaned orders")
    sheet.append([ROW, *frame.columns])
    for row in frame.itertuples():
        cells = []
        for value in row:
            if pd.isna(value):
                cells.append(None)
            elif isinstance(value, str):
                cell = WriteOnlyCell(sheet, value=value)
                cell.data_type = "s"
                cells.append(cell)
            elif isinstance(value, pd.Timestamp):
                cells.append(value.to_pydatetime())
            else:
                cells.append(value)
        sheet.append(cells)
    with NamedTemporaryFile(dir=path.parent, suffix=".xlsx", delete=False) as staged:
        staged_path = Path(staged.name)
    try:
        workbook.save(staged_path)
        os.replace(staged_path, path)
    finally:
        workbook.close()
        staged_path.unlink(missing_ok=True)


def write_profile(layout: Layout, raw: pd.DataFrame, summary) -> dict:
    """Persist verified source metadata, schema reconciliation, and raw metrics."""
    LOG.info("Profiling %s order lines and %s source columns", len(raw), len(raw.columns))
    definitions = dictionary_mapping()
    profile = profile_data(raw)
    profile["source_sha256"] = summary.digest_after
    profile["malformed_records"] = summary.malformed_rows
    profile["dictionary"] = {"entries": len(definitions), "sha256": DICTIONARY_SHA,
                             "unmatched_source_fields": [column for column in raw
                                                        if column.strip().casefold() not in definitions]}
    write_json(layout.metric("raw_data_profile.json"), profile)
    write_csv(pd.json_normalize(profile["columns"]), layout.metric("raw_data_profile.csv"))
    write_dictionary(layout, profile, definitions)
    return profile


class MalformedRecords(logging.Handler):
    """Capture recoverable and fatal record diagnostics without row values."""

    def __init__(self):
        super().__init__()
        self.records = []

    def emit(self, record: logging.LogRecord) -> None:
        message = record.getMessage()
        if message.startswith("{"):
            event = json.loads(message)
            if event["event"] == "malformed_record":
                self.records.append(event)


def cleaned_path(layout: Layout) -> Path:
    return layout.file("data/cleaned", "cleaned_logistics.csv")


def clean_and_export(layout: Layout, raw: pd.DataFrame, summary, malformed: list[dict], source: Path) -> dict:
    """Assess the raw rules, clean, and publish audited output tables."""
    LOG.info("Assessing raw rules and cleaning source records")
    raw_rules = validate_data(raw.rename(columns=column_mapping(raw.columns)), integrity=True)
    result = clean_data(raw)
    cleaned = result.data
    rejected = result.rejected
    rejected["source_line_start"] = pd.NA
    rejected["source_line_end"] = pd.NA
    malformed_rows = [{"source_record": item["record"], "rule_ids": item["reason"],
                       "source_line_start": item["line_start"], "source_line_end": item["line_end"]}
                      for item in malformed]
    if malformed_rows:
        rejected = pd.concat([rejected, pd.DataFrame(malformed_rows)], ignore_index=True)
    rejected["reason"] = rejected["rule_ids"].str.replace("_", " ", regex=False).str.replace("|", "; ", regex=False)
    rejected["processed_at_utc"] = datetime.now(timezone.utc).isoformat()
    if rejected[ROW].duplicated().any() or len(cleaned) + len(rejected) != len(raw) + summary.malformed_rows:
        raise ValueError("Source-to-output record reconciliation failed.")
    clean_rules = validate_data(cleaned, integrity=True)
    if any(rule["severity"] == "Critical" and rule["status"] == "failed" for rule in clean_rules):
        failures = [rule["rule_id"] for rule in clean_rules
                    if rule["severity"] == "Critical" and rule["status"] == "failed"]
        raise ValueError(f"Cleaned data failed critical rules: {', '.join(failures)}")
    LOG.info("Exporting %s cleaned and %s rejected records", len(cleaned), len(rejected))
    write_csv(cleaned, cleaned_path(layout), index=True)
    export_xlsx(cleaned, layout.file("data/cleaned", "cleaned_logistics.xlsx"))
    write_csv(rejected.sort_values(ROW), layout.file("data/rejected", "rejected_records.csv"))
    profile = profile_data(cleaned, normalized=True)
    metadata = {
        "source": source.name, "source_sha256": summary.digest_after,
        "source_rows": len(raw) + summary.malformed_rows, "ingested_rows": len(raw),
        "malformed_records": summary.malformed_rows, "cleaned_rows": len(cleaned),
        "rejected_rows": len(rejected), "column_mapping": result.mapping,
        "cleaned_sha256": sha256_file(cleaned_path(layout)),
        "raw_profile_sha256": sha256_file(layout.metric("raw_data_profile.json")),
        "operations": result.operations, "business_keys": result.key_review,
    }
    write_json(layout.metric("raw_validation.json"), raw_rules)
    write_json(layout.metric("cleaned_data_profile.json"), profile)
    write_json(layout.metric("run_metadata.json"), metadata)
    return metadata


def checked_metadata(layout: Layout, source: Path) -> dict:
    """Reject stale or replaced cached data before deriving downstream evidence."""
    metadata = read_json(layout.metric("run_metadata.json"))
    if sha256_file(source) != metadata["source_sha256"]:
        raise IngestionError("The input does not match the source digest recorded by cleaning.")
    if sha256_file(cleaned_path(layout)) != metadata["cleaned_sha256"]:
        raise IngestionError("The cleaned CSV does not match its recorded digest.")
    if sha256_file(layout.metric("raw_data_profile.json")) != metadata["raw_profile_sha256"]:
        raise IngestionError("The raw profile does not match the cleaning run.")
    return metadata


def load_cleaned(layout: Layout) -> pd.DataFrame:
    return pd.read_csv(cleaned_path(layout), dtype="string", keep_default_na=False,
                       encoding="utf-8").drop(columns=ROW)


def compare(raw: dict, cleaned: dict, raw_rules: list[dict], clean_rules: list[dict]) -> list[dict]:
    """Compare the common column set and comparable record-level business rules."""
    fields = {column["standardized"] for column in cleaned["columns"]}

    def measurements(profile, rules, comparable_rules):
        columns = [column for column in profile["columns"] if column["standardized"] in fields]
        rows = profile["rows"]
        missing = sum(column["missing"] for column in columns)
        eligible = [rule for rule in rules if rule["rule_id"] in comparable_rules]
        evaluated = sum(rule["records_evaluated"] for rule in eligible)
        chronology = next((rule["records_failed"] for rule in rules if rule["rule_id"] == "CHRONOLOGY"), 0)
        return {
            "Total records": rows, "Missing values": missing, "Exact duplicates": profile["exact_duplicates"],
            "Invalid dates": sum(column.get("invalid_dates", 0) for column in columns),
            "Invalid numerical values": sum(column.get("invalid_numeric", 0) for column in columns),
            "Inconsistent categories": sum(column.get("inconsistent_categories", 0) for column in columns),
            "Chronology violations": chronology,
            "Completeness (%)": round(100 * (1 - missing / (rows * len(columns))), 6),
            "Uniqueness (%)": round(100 * (1 - profile["exact_duplicates"] / rows), 6),
            "Validation pass rate (%)": round(100 * sum(rule["records_passed"] for rule in eligible) / evaluated, 6),
            "Eligible cells": rows * len(columns), "Business rule evaluations": evaluated,
        }

    def comparable(rules):
        return {rule["rule_id"] for rule in rules if rule["records_evaluated"]
                and rule["severity"] != "Informational" and rule["rule_id"] not in {"SCHEMA", "NONEMPTY", "INTEGRITY"}}

    common = comparable(raw_rules) & comparable(clean_rules)
    first, last = (measurements(profile, rules, common)
                   for profile, rules in ((raw, raw_rules), (cleaned, clean_rules)))
    return [{"metric": name, "before": value, "after": last[name], "change": round(last[name] - value, 6)}
            for name, value in first.items()]


def validate_and_compare(layout: Layout, source: Path) -> None:
    LOG.info("Validating exported data and generating before-and-after metrics")
    metadata = checked_metadata(layout, source)
    cleaned = load_cleaned(layout)
    if len(cleaned) != metadata["cleaned_rows"]:
        raise ValueError("Cleaned artifact row count differs from the run metadata.")
    rules = validate_data(cleaned, integrity=True)
    write_json(layout.metric("validation_report.json"), rules)
    write_csv(pd.DataFrame(rules), layout.metric("validation_report.csv"))
    if any(rule["severity"] == "Critical" and rule["status"] == "failed" for rule in rules):
        raise ValueError("The exported dataset failed critical validation.")
    comparison = compare(read_json(layout.metric("raw_data_profile.json")),
                         read_json(layout.metric("cleaned_data_profile.json")),
                         read_json(layout.metric("raw_validation.json")), rules)
    write_json(layout.metric("quality_comparison.json"), comparison)
    write_csv(pd.DataFrame(comparison), layout.metric("quality_comparison.csv"))
    write_json(layout.metric("validation_provenance.json"), {
        name: sha256_file(layout.metric(name)) for name in (
            "run_metadata.json", "quality_comparison.json", "validation_report.json",
        )
    })


def check_evidence(layout: Layout, provenance: str) -> None:
    """Ensure a downstream stage consumes artifacts from the same verified run."""
    expected = read_json(layout.metric(provenance))
    for name, digest in expected.items():
        entry = Path(name)
        if len(entry.parts) == 1:
            artifact = layout.metric(name)
        elif entry.parts[:2] == ("outputs", "charts") and len(entry.parts) == 3:
            artifact = layout.file("outputs/charts", entry.name)
        else:
            raise IngestionError("Evidence contains an invalid artifact path.")
        if sha256_file(artifact) != digest:
            raise IngestionError(f"Evidence has changed since it was generated: {artifact.name}.")


def run(stage: str, source: Path, layout: Layout, *, timings=None) -> None:
    """Execute the requested subset of the workflow."""
    started = perf_counter()
    timings = {} if timings is None else timings
    if stage in {"all", "profile", "clean"}:
        capture = MalformedRecords()
        LOG.addHandler(capture)
        try:
            LOG.info("Ingesting source %s", source.name)
            raw, summary = load_input(source)
        finally:
            LOG.removeHandler(capture)
        timings["ingestion_seconds"] = perf_counter() - started
        profile_start = perf_counter()
        write_profile(layout, raw, summary)
        timings["profiling_seconds"] = perf_counter() - profile_start
        if stage in {"all", "clean"}:
            clean_start = perf_counter()
            clean_and_export(layout, raw, summary, capture.records, source)
            timings["cleaning_and_export_seconds"] = perf_counter() - clean_start
        del raw
    if stage in {"all", "validate"}:
        validation_start = perf_counter()
        validate_and_compare(layout, source)
        timings["validation_seconds"] = perf_counter() - validation_start
    if stage in {"all", "visualize"}:
        from src.visualization import generate_charts, workflow_chart
        visualization_start = perf_counter()
        LOG.info("Generating visualizations")
        checked_metadata(layout, source)
        check_evidence(layout, "validation_provenance.json")
        directory = layout.file("outputs/charts", "workflow.png").parent
        figures = generate_charts(read_json(layout.metric("raw_data_profile.json")),
                                  read_json(layout.metric("cleaned_data_profile.json")),
                                  read_json(layout.metric("quality_comparison.json")),
                                  read_json(layout.metric("validation_report.json")),
                                  load_cleaned(layout), directory)
        workflow_chart(directory / "workflow.png")
        write_json(layout.metric("chart_manifest.json"), figures)
        write_json(layout.metric("chart_provenance.json"), {
            name: sha256_file(layout.metric(name))
            for name in ("validation_provenance.json", "chart_manifest.json")
        } | {
            f"outputs/charts/{name}": sha256_file(directory / name)
            for name in ("workflow.png", *(figure["file"] for figure in figures))
        })
        timings["visualization_seconds"] = perf_counter() - visualization_start
    if stage in {"all", "report"}:
        from src.report_generator import generate_report
        report_start = perf_counter()
        LOG.info("Generating Word report")
        checked_metadata(layout, source)
        check_evidence(layout, "validation_provenance.json")
        check_evidence(layout, "chart_provenance.json")
        generate_report(layout)
        timings["report_seconds"] = perf_counter() - report_start
    timings["total_seconds"] = perf_counter() - started
    LOG.info("Stage %s completed", stage)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=config.DATACO_SOURCE)
    parser.add_argument("--output-dir", type=Path, default=config.ROOT)
    parser.add_argument("--stage", choices=STAGES, default="all")
    parser.add_argument("--timings", action="store_true", help="Write pipeline phase timing evidence.")
    args = parser.parse_args(argv)
    root = args.output_dir.resolve()
    source = args.input.resolve()
    data_outputs = {
        root / "data/cleaned/cleaned_logistics.csv",
        root / "data/cleaned/cleaned_logistics.xlsx",
        root / "data/rejected/rejected_records.csv",
    }
    if source in {path.resolve() for path in data_outputs}:
        parser.error("The input cannot also be a pipeline output.")
    layout = Layout(root)
    handlers = []
    try:
        log_path = layout.file("outputs/logs", "pipeline.log")
        handlers = [logging.StreamHandler(), logging.FileHandler(log_path, encoding="utf-8")]
        logging.basicConfig(level=logging.INFO, format="[%(levelname)s] %(message)s", handlers=handlers, force=True)
        timings = {}
        run(args.stage, source, layout, timings=timings)
        if args.timings:
            write_json(layout.metric("phase_timings.json"), timings)
    except (IngestionError, OSError, ValueError) as error:
        if handlers:
            LOG.error("%s", error)
        else:
            print(f"Pipeline error: {error}")
        return 1
    finally:
        for handler in handlers:
            logging.getLogger().removeHandler(handler)
            handler.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

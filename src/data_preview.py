"""Display a bounded preview and aggregate statistics for an input dataset."""

import argparse
import json
import logging
from collections import deque
from dataclasses import dataclass
from math import isfinite
from pathlib import Path

import config
from src.data_collection import IngestionError, audit, download_dataco, stream_dataset


@dataclass
class NumericStats:
    count: int = 0
    minimum: float | None = None
    maximum: float | None = None
    mean: float = 0.0

    def add(self, value):
        try:
            if isinstance(value, bool):
                return
            number = float(value)
        except (TypeError, ValueError, OverflowError):
            return
        if isfinite(number):
            self.count += 1
            self.minimum = number if self.minimum is None else min(self.minimum, number)
            self.maximum = number if self.maximum is None else max(self.maximum, number)
            self.mean += number / self.count - self.mean / self.count


def build_preview(path, *, sheet=None, measurements=(), logger=logging.getLogger(__name__)):
    """Return bounded row samples, inferred observations, and aggregate measurements."""
    first = []
    last = deque(maxlen=config.PREVIEW_ROWS)
    selected = {name.casefold() for name in measurements}
    if Path(path).resolve() == config.DATACO_SOURCE:
        selected.update(config.DATACO_MEASUREMENTS)
    with stream_dataset(path, sheet=sheet, logger=logger) as (summary, rows):
        names = tuple(name.strip().casefold() for name in summary.columns)
        sensitive = {index for index, name in enumerate(names) if name in config.SENSITIVE_COLUMNS}
        numeric = {
            index: NumericStats()
            for index, name in enumerate(names)
            if name in selected and index not in sensitive
        }
        types = [set() for _ in names]
        empty = [0 for _ in names]
        for row in rows:
            if len(first) < config.PREVIEW_ROWS:
                first.append(row)
            last.append(row)
            for index, value in enumerate(row):
                if value is None or value == "":
                    empty[index] += 1
                else:
                    types[index].add(type(value).__name__)
            for index, stats in numeric.items():
                stats.add(row[index])

    columns = []
    for index, name in enumerate(summary.columns):
        column = {"name": name, "observed_types": sorted(types[index]), "empty_count": empty[index]}
        if index in numeric:
            stats = numeric[index]
            column["numeric"] = {
                "count": stats.count, "min": stats.minimum, "max": stats.maximum,
                "mean": stats.mean if stats.count else None,
            }
        columns.append(column)
    return {
        "dimensions": [summary.valid_rows, len(columns)],
        "malformed_records": summary.malformed_rows,
        "sha256_before": summary.digest_before,
        "sha256_after": summary.digest_after,
        "columns": columns,
        "first_rows": [_redact(row, sensitive) for row in first],
        "last_rows": [_redact(row, sensitive) for row in last],
    }


def _redact(row, sensitive):
    return tuple("[redacted]" if index in sensitive else value
                 for index, value in enumerate(row))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--input", type=Path, default=config.DATACO_SOURCE)
    source.add_argument("--download", action="store_true", help="Acquire DataCo from Mendeley.")
    parser.add_argument("--sheet", help="Excel worksheet name.")
    parser.add_argument("--measure", action="append", default=[], help="Numeric column to summarize.")
    args = parser.parse_args(argv)
    logger = logging.getLogger("logistics.ingestion.cli")
    logger.setLevel(logging.INFO)
    logger.propagate = False
    try:
        config.AUDIT_LOG.parent.mkdir(parents=True, exist_ok=True)
        handler = logging.FileHandler(config.AUDIT_LOG, encoding="utf-8")
    except OSError:
        parser.exit(1, "Error: unable to open the ingestion audit log.\n")
    logger.addHandler(handler)
    try:
        path = download_dataco(logger=logger) if args.download else args.input
        preview = build_preview(path, sheet=args.sheet, measurements=args.measure, logger=logger)
        print(json.dumps(preview, default=str, indent=2))
    except IngestionError as error:
        audit(logger, "ingestion_error", error=str(error))
        parser.exit(1, f"Error: {error}\n")
    finally:
        logger.removeHandler(handler)
        handler.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

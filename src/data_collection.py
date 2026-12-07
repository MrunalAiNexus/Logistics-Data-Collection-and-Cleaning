"""Stream input files and verify their byte integrity."""

import csv
import hashlib
import json
import logging
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryFile
from time import perf_counter

import requests
from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException
from zipfile import BadZipFile

import config

LOGGER = logging.getLogger(__name__)


class IngestionError(Exception):
    """An input could not be acquired, parsed, or verified."""


class IntegrityError(IngestionError):
    """The input did not match its expected SHA-256 digest."""


@dataclass
class IngestionSummary:
    columns: tuple[str, ...] = ()
    valid_rows: int = 0
    malformed_rows: int = 0
    digest_before: str | None = None
    digest_after: str | None = None
    source_record: int = 0


def audit(logger, event, **fields):
    """Log structured metadata without including input field values."""
    logger.info(json.dumps({
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "event": event,
        **fields,
    }))


def sha256_file(path):
    """Compute SHA-256 in bounded memory."""
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _csv_encoding(path, candidates):
    for encoding in candidates:
        try:
            with path.open(encoding=encoding, newline="") as stream:
                while stream.read(config.BLOCK_SIZE):
                    pass
        except UnicodeDecodeError:
            continue
        return encoding
    raise IngestionError("The CSV does not decode using the configured encodings.")


def _csv_records(stream):
    reader = csv.reader(stream, strict=True)
    record = 0
    while True:
        start = reader.line_num + 1
        try:
            row = next(reader)
        except StopIteration:
            return
        except csv.Error:
            yield record + 1, start, max(start, reader.line_num), None
            return
        record += 1
        yield record, start, reader.line_num, row


def _valid_rows(records, summary, logger):
    for record, start, end, row in records:
        if row is None or len(row) != len(summary.columns):
            summary.malformed_rows += 1
            audit(
                logger, "malformed_record", record=record, line_start=start,
                line_end=end, expected_width=len(summary.columns),
                observed_width=None if row is None else len(row),
                reason="invalid_csv_syntax" if row is None else "width_mismatch",
            )
            if row is None:
                raise IngestionError(f"Invalid CSV syntax on lines {start}–{end}.")
            continue
        summary.valid_rows += 1
        summary.source_record = record
        yield tuple(row)
    if not summary.valid_rows:
        raise IngestionError("The input contains no valid data records.")


def _read_header(records, summary, logger):
    first = next(records, None)
    if first is None:
        raise IngestionError("The input is empty.")
    header = first[3]
    if header is None:
        summary.malformed_rows += 1
        audit(logger, "malformed_record", record=1, line_start=first[1],
              line_end=first[2], reason="invalid_csv_header")
        raise IngestionError("Invalid CSV syntax in the header.")
    if not header or any(not isinstance(name, str) or not name.strip() for name in header):
        raise IngestionError("Column headers must be nonempty text.")
    if len(set(header)) != len(header):
        raise IngestionError("Column headers must be unique.")
    return tuple(header)


def _worksheet_records(worksheet):
    worksheet.reset_dimensions()
    rows = worksheet.iter_rows(values_only=True)
    header = next(rows, None)
    if header is None:
        return
    width = len(header)
    yield 1, 1, 1, header
    for number, row in enumerate(rows, 2):
        if len(row) > width and all(value is None for value in row[width:]):
            row = row[:width]
        row += (None,) * max(0, width - len(row))
        yield number, number, number, row


@contextmanager
def stream_dataset(path, *, expected_sha256=None, encodings=None, sheet=None, logger=LOGGER):
    """Yield a summary and single-pass row iterator. Consume rows inside the context."""
    path = Path(path)
    suffix = path.suffix.lower()
    summary = IngestionSummary()
    started = perf_counter()
    status = "failed"
    audit(logger, "ingestion_started", source=path.name, format=suffix)
    try:
        if not path.is_file():
            raise IngestionError("The input file does not exist or is not a regular file.")
        if suffix not in {".csv", ".xlsx"}:
            raise IngestionError("Unsupported input format. Use CSV or XLSX.")
        if sheet is not None and suffix != ".xlsx":
            raise IngestionError("Worksheet selection requires an XLSX input.")
        if path.resolve() == config.DATACO_SOURCE:
            expected_sha256 = expected_sha256 or config.DATACO_SHA256
            encodings = encodings or (config.DATACO_ENCODING,)
        summary.digest_before = sha256_file(path)
        if expected_sha256 and summary.digest_before != expected_sha256.lower():
            raise IntegrityError("The input SHA-256 differs from the expected digest.")
        if suffix == ".csv":
            encoding = _csv_encoding(path, encodings or config.CSV_ENCODINGS)
            audit(logger, "input_opened", encoding=encoding)
            with path.open(encoding=encoding, newline="") as stream:
                records = _csv_records(stream)
                summary.columns = _read_header(records, summary, logger)
                rows = _valid_rows(records, summary, logger)
                yield summary, rows
                for _ in rows:
                    pass
        else:
            workbook = load_workbook(path, read_only=True, data_only=False)
            try:
                if sheet is not None and sheet not in workbook.sheetnames:
                    raise IngestionError("The requested worksheet does not exist.")
                if sheet is None and not workbook.worksheets:
                    raise IngestionError("The workbook has no data worksheets.")
                worksheet = workbook[sheet] if sheet is not None else workbook.worksheets[0]
                if worksheet not in workbook.worksheets:
                    raise IngestionError("The requested sheet is not a data worksheet.")
                audit(logger, "input_opened", worksheet=worksheet.title)
                records = _worksheet_records(worksheet)
                summary.columns = _read_header(records, summary, logger)
                rows = _valid_rows(records, summary, logger)
                yield summary, rows
                for _ in rows:
                    pass
            finally:
                workbook.close()
        status = "completed_with_issues" if summary.malformed_rows else "completed"
    except (OSError, UnicodeError, BadZipFile, InvalidFileException, ValueError) as error:
        raise IngestionError(f"The input could not be read ({type(error).__name__}).") from error
    finally:
        integrity = "unverified"
        try:
            if summary.digest_before is not None:
                try:
                    summary.digest_after = sha256_file(path)
                except OSError as error:
                    status = "failed"
                    raise IntegrityError("The source could not be rehashed after ingestion.") from error
                if summary.digest_before != summary.digest_after:
                    integrity = "changed"
                    status = "failed"
                    raise IntegrityError("The source changed during ingestion.")
                integrity = "unchanged"
        finally:
            audit(
                logger, "ingestion_finished", source=path.name, status=status,
                integrity=integrity, sha256_before=summary.digest_before,
                sha256_after=summary.digest_after, columns=len(summary.columns),
                valid_rows=summary.valid_rows, malformed_rows=summary.malformed_rows,
                elapsed_seconds=round(perf_counter() - started, 3),
            )


def download_dataco(*, logger=LOGGER):
    """Acquire the configured publisher file after verifying its staged bytes."""
    path = config.DATACO_SOURCE
    if path.exists():
        raise IngestionError("The DataCo source already exists.")
    try:
        with TemporaryFile() as staged:
            with requests.get(config.DATACO_URL, stream=True, timeout=config.DOWNLOAD_TIMEOUT) as response:
                response.raise_for_status()
                for block in response.iter_content(chunk_size=config.BLOCK_SIZE):
                    staged.write(block)
            staged.seek(0)
            digest = hashlib.file_digest(staged, "sha256").hexdigest()
            if digest != config.DATACO_SHA256:
                raise IntegrityError("The download SHA-256 differs from the publisher file digest.")
            staged.seek(0)
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("xb") as target:
                try:
                    while block := staged.read(config.BLOCK_SIZE):
                        target.write(block)
                    target.flush()
                except OSError:
                    target.close()
                    path.unlink()
                    raise
    except (requests.RequestException, OSError) as error:
        raise IngestionError(f"DataCo acquisition failed ({type(error).__name__}).") from error
    audit(logger, "source_downloaded", source=path.name, sha256=digest)
    return path

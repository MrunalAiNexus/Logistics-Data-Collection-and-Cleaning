import hashlib
import json
import logging

import pytest
from openpyxl import Workbook

import config
from src.data_collection import IngestionError, IntegrityError, download_dataco, sha256_file, stream_dataset
from src.data_preview import build_preview, main


def read_all(path, **options):
    with stream_dataset(path, **options) as (summary, rows):
        values = list(rows)
    return summary, values


def test_csv_preserves_literals_and_raw_bytes(tmp_path):
    path = tmp_path / "input.CSV"
    original = b"Order ID, Notes ,Empty\r\n001, NA ,\r\n002,NA,\r\n"
    path.write_bytes(original)
    digest = hashlib.sha256(original).hexdigest()
    summary, rows = read_all(path, expected_sha256=digest)

    assert summary.columns == ("Order ID", " Notes ", "Empty")
    assert rows == [("001", " NA ", ""), ("002", "NA", "")]
    assert summary.digest_before == summary.digest_after == sha256_file(path) == digest
    assert path.read_bytes() == original


def test_excel_reads_selected_sheet_and_preserves_values(tmp_path):
    path = tmp_path / "input.xlsx"
    workbook = Workbook()
    workbook.active.append(["Default"])
    workbook.active.append(["first sheet"])
    sheet = workbook.create_sheet("Orders")
    sheet.append(["Order ID", "Quantity", "Note", "Formula"])
    sheet.append(["001", 5, None, "=2+3"])
    sheet.append(["002"])
    workbook.save(path)
    workbook.close()
    before = sha256_file(path)
    summary, rows = read_all(path, sheet="Orders")
    assert summary.columns == ("Order ID", "Quantity", "Note", "Formula")
    assert rows == [("001", 5, None, "=2+3"), ("002", None, None, None)]
    assert read_all(path)[1] == [("first sheet",)]
    assert sha256_file(path) == before
    with pytest.raises(IngestionError, match="worksheet does not exist"):
        read_all(path, sheet="Unknown")


def test_csv_encoding_fallback(tmp_path):
    path = tmp_path / "cities.csv"
    path.write_bytes("City\nBogotá\n".encode("cp1252"))
    assert read_all(path)[1] == [("Bogotá",)]


@pytest.mark.parametrize(("filename", "contents", "message"), [
    ("missing.csv", None, "does not exist"),
    ("orders.txt", b"Order ID\n001\n", "Unsupported"),
    ("empty.csv", b"", "empty"),
    ("headers.csv", b"Order ID\n", "no valid data records"),
    ("duplicate.csv", b"ID,ID\n1,2\n", "unique"),
    ("invalid.xlsx", b"not a workbook", "could not be read"),
])
def test_invalid_inputs(tmp_path, filename, contents, message):
    path = tmp_path / filename
    if contents is not None:
        path.write_bytes(contents)
    with pytest.raises(IngestionError, match=message):
        read_all(path)


def test_width_mismatches_are_counted_and_logged(tmp_path, caplog):
    path = tmp_path / "orders.csv"
    path.write_bytes(b'ID,Note\n001,"two\nlines"\n002\n003,bad,extra\n004,ok\n')
    with caplog.at_level(logging.INFO):
        summary, rows = read_all(path)
    events = [json.loads(record.message) for record in caplog.records]
    malformed = [event for event in events if event["event"] == "malformed_record"]
    assert [(event["record"], event["line_start"], event["observed_width"])
            for event in malformed] == [(3, 4, 1), (4, 5, 3)]
    assert rows == [("001", "two\nlines"), ("004", "ok")]
    assert summary.valid_rows == summary.malformed_rows == 2
    assert events[-1]["status"] == "completed_with_issues"
    assert "bad,extra" not in caplog.text


def test_invalid_quoting_fails_and_logs_line_range(tmp_path, caplog):
    path = tmp_path / "broken.csv"
    path.write_text('ID,Note\n001,ok\n002,"unclosed\ncontinuation', encoding="utf-8")
    with caplog.at_level(logging.INFO), pytest.raises(IngestionError, match="Invalid CSV syntax"):
        read_all(path)
    event = next(json.loads(record.message) for record in caplog.records
                 if '"malformed_record"' in record.message)
    assert (event["line_start"], event["line_end"]) == (3, 4)
    assert "unclosed" not in caplog.text


def test_expected_checksum_mismatch(tmp_path):
    path = tmp_path / "orders.csv"
    path.write_bytes(b"ID\n1\n")
    with pytest.raises(IntegrityError, match="expected digest"):
        read_all(path, expected_sha256="0" * 64)


def test_source_change_detected_when_stream_closes(tmp_path):
    path = tmp_path / "orders.csv"
    path.write_bytes(b"ID\n1\n")
    with pytest.raises(IntegrityError, match="changed during ingestion"):
        with stream_dataset(path) as (_, rows):
            assert list(rows) == [("1",)]
            with path.open("ab") as stream:
                stream.write(b"2\n")


@pytest.mark.parametrize("count", [3, 25])
def test_preview_samples_statistics_and_redaction(tmp_path, count):
    path = tmp_path / "orders.csv"
    path.write_text("Order ID,Quantity,Customer Email\n" + "".join(
        f"{index:03},{index},private@example.test\n" for index in range(1, count + 1)
    ), encoding="utf-8")
    preview = build_preview(path, measurements=["Quantity"])
    assert preview["dimensions"] == [count, 3]
    assert len(preview["first_rows"]) == len(preview["last_rows"]) == min(count, 10)
    assert preview["first_rows"][0] == ("001", "1", "[redacted]")
    assert preview["last_rows"][0][0] == f"{max(1, count - 9):03}"
    assert preview["last_rows"][-1][0] == f"{count:03}"
    assert "numeric" not in preview["columns"][0]
    assert preview["columns"][1]["numeric"]["mean"] == pytest.approx((count + 1) / 2)


def test_preview_command_writes_audit_log(tmp_path, monkeypatch, capsys):
    source = tmp_path / "orders.csv"
    source.write_bytes(b"ID\n001\n")
    log = tmp_path / "logs" / "ingestion.jsonl"
    monkeypatch.setattr(config, "AUDIT_LOG", log)
    assert main(["--input", str(source)]) == 0
    assert json.loads(capsys.readouterr().out)["first_rows"] == [["001"]]
    events = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
    assert events[-1]["status"] == "completed"
    assert events[-1]["integrity"] == "unchanged"


@pytest.mark.parametrize("valid_digest", [True, False])
def test_download_verifies_before_creating_raw_file(tmp_path, monkeypatch, valid_digest):
    payload = b"ID\n001\n"
    target = tmp_path / "raw" / "orders.csv"
    monkeypatch.setattr(config, "DATACO_SOURCE", target)
    monkeypatch.setattr(config, "DATACO_SHA256",
                        hashlib.sha256(payload).hexdigest() if valid_digest else "0" * 64)

    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def raise_for_status(self):
            pass

        def iter_content(self, chunk_size):
            yield payload

    monkeypatch.setattr("src.data_collection.requests.get", lambda *args, **kwargs: Response())
    if valid_digest:
        assert download_dataco() == target
        with pytest.raises(IngestionError, match="already exists"):
            download_dataco()
        assert target.read_bytes() == payload
    else:
        with pytest.raises(IntegrityError, match="download SHA-256"):
            download_dataco()
        assert not target.exists()

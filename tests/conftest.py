"""Capture optional test evidence from real pytest execution."""
import csv
import json
from pathlib import Path

import pytest

RESULTS = pytest.StashKey[list]()


def pytest_addoption(parser):
    parser.addoption("--evidence-dir", type=Path, help="Write test summary JSON and CSV to this directory.")


def pytest_configure(config):
    config.stash[RESULTS] = []


@pytest.hookimpl(wrapper=True)
def pytest_runtest_makereport(item, call):
    report = yield
    if report.when == "call" or (report.when in {"setup", "teardown"} and not report.passed):
        title = item.originalname or item.name
        expected = (getattr(item.obj, "__doc__", None) or
                    f"Assertions for {title.replace('test_', '').replace('_', ' ')} hold.").strip()
        actual = "Assertions completed." if report.passed else report.longreprtext
        item.config.stash[RESULTS].append({
            "test_id": item.nodeid if report.when == "call" else f"{item.nodeid}::{report.when}",
            "title": title.replace("test_", "").replace("_", " ").capitalize(),
            "expected": expected,
            "actual": actual,
            "status": report.outcome,
        })
    return report


def pytest_sessionfinish(session, exitstatus):
    directory = session.config.getoption("--evidence-dir")
    if directory is None:
        return
    directory.mkdir(parents=True, exist_ok=True)
    tests = session.config.stash[RESULTS]
    counts = {status: sum(item["status"] == status for item in tests)
              for status in ("passed", "failed", "skipped")}
    with (directory / "test_summary.json").open("w", encoding="utf-8") as stream:
        json.dump({"exit_code": int(exitstatus), "counts": counts, "tests": tests}, stream, indent=2)
    with (directory / "test_summary.csv").open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, ["test_id", "title", "expected", "actual", "status"])
        writer.writeheader()
        writer.writerows(tests)

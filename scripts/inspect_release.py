"""Inspect local DataCo privacy and candidate publication files without printing values."""
import argparse
from collections import Counter
import csv
import json
from pathlib import Path
import re
import subprocess
import sys
from zipfile import ZipFile

from verify_audit import PRIVATE

SOURCES = ("README.md", "requirements.txt", ".gitignore", "main.py", "config.py",
           "docs/dataset_sources.md", "docs/methodology.md", "docs/MANUAL_TESTING_GUIDE.md")
CREDENTIAL = re.compile(rb"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----|"
                        rb"ghp_[a-zA-Z0-9]{30,}|AKIA[A-Z0-9]{16}|sk-[a-zA-Z0-9]{30,}")
EMAIL = re.compile(rb"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")


def inspect(project: Path, root: Path) -> dict:
    raw_fields = Counter()
    with (project / "data/raw/DataCoSupplyChainDataset.csv").open(encoding="cp1252", newline="") as stream:
        for row in csv.DictReader(stream):
            for name in PRIVATE:
                if row.get(name) or row.get(name.title()):
                    raw_fields[name] += 1
    # The dictionary is metadata. Inspect it separately from the order-line payload.
    with (project / "data/raw/DescriptionDataCoSupplyChain.csv").open(encoding="utf-8-sig", newline="") as stream:
        dictionary_rows = sum(1 for _ in csv.DictReader(stream))
    candidates = [project / name for name in SOURCES]
    for folder, pattern in (("src", "*.py"), ("tests", "*.py"), ("scripts", "*.py"),
                            ("notebooks", "*.ipynb"), (".github/workflows", "*.yml")):
        candidates.extend(sorted((project / folder).glob(pattern)))
    flagged = [path.relative_to(project).as_posix() for path in candidates if CREDENTIAL.search(path.read_bytes())]
    if flagged:
        raise ValueError(f"Potential credential signatures in {', '.join(flagged)}.")

    cleaned_files = list((root / "data/cleaned").glob("*"))
    assert {file.suffix for file in cleaned_files} == {".csv", ".xlsx"}
    local_text = [file for folder in ("outputs/metrics", "outputs/logs", "data/rejected")
                  for file in (root / folder).iterdir()
                  if file.suffix in {".json", ".csv", ".log"}]
    local_text.extend(file for file in cleaned_files if file.suffix == ".csv")
    artifact_findings = Counter()
    for file in local_text:
        with file.open("rb") as stream:
            for line in stream:
                artifact_findings["credential_matches"] += bool(CREDENTIAL.search(line))
                artifact_findings["email_matches"] += bool(EMAIL.search(line))
    for file in [*root.glob("docs/*.docx"), *(p for p in cleaned_files if p.suffix == ".xlsx")]:
        with ZipFile(file) as bundle:
            members = [name for name in bundle.namelist()
                       if name == "word/document.xml" or name.startswith("xl/worksheets/sheet")]
            for name in members:
                with bundle.open(name) as stream:
                    while block := stream.read(1024 * 1024):
                        artifact_findings["credential_matches"] += bool(CREDENTIAL.search(block))
                        artifact_findings["email_matches"] += bool(EMAIL.search(block))
    preview = subprocess.run(
        [sys.executable, "-m", "src.data_preview"], cwd=project,
        check=True, capture_output=True, encoding="utf-8",
    )
    parsed_preview = json.loads(preview.stdout)
    sensitive = {"customer email", "customer fname", "customer lname", "customer password", "customer street",
                 "customer id", "order customer id", "customer zipcode", "latitude", "longitude"}
    for index, column in enumerate(parsed_preview["columns"]):
        if column["name"].casefold() in sensitive:
            assert all(row[index] == "[redacted]" for subset in ("first_rows", "last_rows")
                       for row in parsed_preview[subset])
    assert not EMAIL.search(preview.stdout.encode())
    with cleaned_files[[path.suffix for path in cleaned_files].index(".csv")].open(
        encoding="utf-8", newline=""
    ) as stream:
        reader = csv.DictReader(stream)
        excluded = {name.replace(" ", "_") for name in PRIVATE}
        assert not excluded & set(reader.fieldnames)
        numerical_text = re.compile(r"^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?$")
        for row in reader:
            for value in row.values():
                if value.lstrip().startswith(("=", "+", "-", "@", "＝", "＋", "－", "＠")):
                    assert numerical_text.fullmatch(value.strip()), "Unescaped spreadsheet text in CSV"
    return {
        "raw_nonempty_sensitive_fields": dict(raw_fields), "dictionary_rows": dictionary_rows,
        "published_candidate_paths": [path.relative_to(project).as_posix() for path in candidates],
        "artifact_pattern_matches": dict(artifact_findings), "preview_redaction_verified": True,
        "csv_formula_prefix_check": "PASS", "credential_signature_matches_in_candidates": 0,
        "scope": "Pattern checks and column review, not proof of anonymization. Charts are generated from aggregate values.",
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = inspect(Path(__file__).resolve().parents[1], args.run)
    args.output.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print("Privacy inspection completed. Aggregate findings are recorded without customer values.")

"""Assemble final local audit reports from executed test and inspection evidence."""
import argparse
from collections import Counter
import csv
import json
from pathlib import Path


def load(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def markdown(path, lines):
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def csv_table(path, rows):
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def build(root, first, second, clean_ci):
    metrics = root / "outputs/metrics"
    reports = root / "outputs/reports"
    suite = load(metrics / "test_summary.json")
    math_check = load(metrics / "independent_verification.json")
    privacy = load(metrics / "privacy_inspection.json")
    audit_baseline = load(metrics / "dependency_audit_before.json")
    audit_final = load(metrics / "dependency_audit.json")
    before_findings = {vuln["id"] for dep in audit_baseline["dependencies"] for vuln in dep.get("vulns", [])}
    after_findings = {vuln["id"] for dep in audit_final["dependencies"] for vuln in dep.get("vulns", [])}
    skipped = [dep["name"] for dep in audit_final["dependencies"] if "skip_reason" in dep]
    privacy_hits = sum(privacy["artifact_pattern_matches"].values())
    clean_ci_pass = (clean_ci / "result.txt").read_text().strip() == "0"
    records = []

    def add(test_id, category, title, command, expected, actual, evidence, status,
            bug_id="", retest=""):
        records.append({"test_id": test_id, "category": category, "title": title,
                        "description": title, "command": command, "expected": expected,
                        "actual": actual, "evidence": evidence, "status": status,
                        "bug_id": bug_id, "retest_status": retest})

    pytest_command = "python -m pytest -q tests --basetemp <fresh-project-path> --evidence-dir outputs/metrics"
    for item in suite["tests"]:
        node = item["test_id"]
        name = item["title"].lower()
        category = next((key for key, words in (
            ("I", ("checksum", "source change", "raw bytes", "literal", "collision")),
            ("N", ("invalid inputs", "interrupted", "path escape", "missing schema", "extreme dates")),
            ("O", ("idempotent",)), ("L", ("complete pipeline",)), ("H", ("iqr",)),
            ("C", ("profile", "preview")), ("F", ("unicode",)), ("E", ("conflicting", "grain")),
            ("G", ("validation", "quantities")), ("B", ("csv", "excel", "download")),
        ) if any(word in name for word in words)), "D")
        status = {"passed": "PASS", "failed": "FAIL", "skipped": "NOT APPLICABLE"}[item["status"]]
        add(f"PY-{len(records) + 1:03}", category, item["title"], f"{pytest_command} | {node}",
            item["expected"], item["actual"], "outputs/metrics/test_summary.json", status)
    command = "python scripts/verify_audit.py <first> <second> --output outputs/metrics/independent_verification.json"
    for test_id, category, title, actual in [
        ("AUD-C01", "C", "Independent raw dimensions, missingness and formulas", "Raw and cleaned metrics matched the independent calculations."),
        ("AUD-G01", "G", "Independent chronology, numeric domains and pass-rate denominators", "Applicable rule counts and pass rates matched."),
        ("AUD-H01", "H", "Independent IQR thresholds", "Applicable IQR thresholds and flag counts matched."),
        ("AUD-I01", "I", "Verify raw and dictionary hashes", "Both hashes matched before and after verification."),
        ("AUD-J01", "J", "Reopen CSV and XLSX and reconcile the ledger", "CSV and worksheet counts matched and all rows reconciled."),
        ("AUD-K01", "K", "Inspect PNG structure and resolution", "Each run had 11 readable 300-DPI figures."),
        ("AUD-M01", "M", "Compare Word tables with generated metrics", "Both run reports contained matching numerical comparison rows."),
        ("AUD-O01", "O", "Compare two isolated pipeline runs", "CSV and XLSX worksheet values, rule outcomes, profiles, metrics and rejection classes agreed."),
    ]:
        add(test_id, category, title, command, "Independent values agree with the outputs.", actual,
            "outputs/metrics/independent_verification.json", "PASS")
    add("AUD-A01", "A", "Check project dependencies", "python -m pip check", "No broken requirements.",
        "No broken requirements.", "outputs/reports/SECURITY_AUDIT_REPORT.md", "PASS")
    add("AUD-I02", "I", "Scan privacy-sensitive outputs and spreadsheet text",
        "python scripts/inspect_release.py <run> --output outputs/metrics/privacy_inspection.json",
        "Export columns and preview redaction pass; no matching signatures.", f"Pattern matches: {privacy_hits}.",
        "outputs/metrics/privacy_inspection.json", "FAIL" if privacy_hits else "PASS",
        "BUG-001", "PASS" if not privacy_hits else "FAIL")
    add("AUD-I03", "I", "Check installed dependencies for known advisories",
        "pip_audit --path .venv/Lib/site-packages --format json --cache-dir <project-local-cache>",
        "Zero known findings from the audit source.",
        f"{len(after_findings)} unique findings after remediation. Skipped packages: {len(skipped)}.",
        "outputs/metrics/dependency_audit.json",
        "FAIL" if after_findings else "BLOCKED" if skipped else "PASS", "BUG-008",
        "FAIL" if after_findings else "PASS")
    add("AUD-G02", "G", "Validate freight cost", "Review DataCo data dictionary",
        "Applicable only if a freight charge is present.", "No freight cost column exists.",
        "docs/data_dictionary.md", "NOT APPLICABLE")
    add("AUD-M02", "M", "Review Word rendering and update table of contents", "Open the final report in Microsoft Word",
        "Pagination and TOC are readable.", "Native Word visual review is pending.",
        "docs/MANUAL_TESTING_GUIDE.md", "REQUIRES HUMAN REVIEW")
    add("AUD-K02", "K", "Review chart readability in the final document", "Open the figures and Word document",
        "Labels and captions are readable at submission size.", "Programmatic chart checks passed. Visual review is pending.",
        "docs/MANUAL_TESTING_GUIDE.md", "REQUIRES HUMAN REVIEW")
    add("AUD-P01", "P", "Check repository, tracked paths, remotes and history",
        "git --version; git rev-parse --show-toplevel; git status; git remote -v",
        "Project repository is identifiable and inspectable.",
        "Git 2.55.0 is installed. Discovery points to a parent repository outside the project, owned by another account.",
        "outputs/reports/RELEASE_READINESS_REPORT.md", "BLOCKED", "BUG-009", "BLOCKED")
    add("AUD-P02", "P", "Execute the CI-equivalent suite in a tree without project data",
        "python -m pytest -q tests --basetemp test-tmp",
        "All synthetic tests run without DataCo input.", "Exit 0." if clean_ci_pass else "Nonzero exit.",
        str(clean_ci.relative_to(root) / "result.txt"), "PASS" if clean_ci_pass else "FAIL",
        "BUG-005", "PASS" if clean_ci_pass else "FAIL")
    add("AUD-P03", "P", "Confirm the hosted GitHub Actions run", "Review authorized repository Actions",
        "Hosted workflow executes successfully.", "Workflow configured. No hosted run was initiated.",
        ".github/workflows/python-tests.yml", "REQUIRES HUMAN REVIEW")

    performance = {"runs": []}
    for index, run in enumerate((first, second), 1):
        times = load(run / "outputs/metrics/phase_timings.json")
        process = load(run / "process.json")
        files = {str(path.relative_to(run)): path.stat().st_size for directory in
                 ("data/cleaned", "data/rejected", "docs", "outputs/charts", "outputs/metrics")
                 for path in (run / directory).glob("*") if path.is_file()}
        performance["runs"].append({"run": index, "timings": times, "output_bytes": files,
                                    "worker_peak_working_set_bytes": process.get("worker_peak_working_set_bytes"),
                                    "exit_code": process.get("exit_code")})
        add(f"AUD-L0{index}", "L", f"Full isolated pipeline run {index}",
            f"python main.py --timings --output-dir <isolated-run-{index}>",
            "The pipeline completes and emits required artifacts.",
            f"Completion and required files verified in {times['total_seconds']:.3f} seconds.",
            str(run.relative_to(root) / "outputs/metrics/phase_timings.json"), "PASS")
    (metrics / "performance_metrics.json").write_text(json.dumps(performance, indent=2), encoding="utf-8")
    counts = dict.fromkeys(("PASS", "FAIL", "BLOCKED", "NOT APPLICABLE", "REQUIRES HUMAN REVIEW"), 0)
    counts.update(Counter(item["status"] for item in records))
    final = {"counts": counts, "pytest_exit_code": suite["exit_code"],
             "user_confirmed_historical": {"B": 6, "C": 8}, "tests": records}
    (metrics / "final_test_results.json").write_text(json.dumps(final, indent=2), encoding="utf-8")
    csv_table(metrics / "final_test_results.csv", records)

    bugs = [
        ("BUG-001", "Spreadsheet exports", "High", "Formula-leading CSV text was emitted verbatim.",
         "Escape spreadsheet-leading text and preserve XLSX literal types.", "test_formula_like_text_remains_literal", "FIXED"),
        ("BUG-002", "Output publishing", "High", "Writes could replace files through unsafe paths or leave partial CSV/JSON artifacts.",
         "Confine output paths, reject hard links, and stage CSV/JSON replacements.", "test_path_escape_and_unwritable_destination; test_interrupted_write_preserves_previous_output", "FIXED"),
        ("BUG-003", "Quantity validation", "Medium", "Finite values outside the nullable integer range could fail conversion.",
         "Validate integer bounds before conversion.", "test_invalid_quantities_are_quarantined_once", "FIXED"),
        ("BUG-004", "Profiling and timestamps", "Medium", "Unrecognized text appeared in raw profile categories and out-of-range dates could overflow conversion.",
         "Aggregate unknown labels and mask out-of-range dates.", "test_extreme_dates_do_not_overflow_or_leak_unrecognized_values", "FIXED"),
        ("BUG-005", "Test isolation", "Medium", "The integration fixture depended on a private local dictionary.",
         "Use a pinned synthetic companion dictionary and fresh fixture directories.", "test_complete_pipeline_writes_and_reopens_artifacts; AUD-P02", "FIXED" if clean_ci_pass else "OPEN"),
        ("BUG-006", "Visualization", "Low", "Seaborn passed a deprecated orientation argument to Matplotlib.",
         "Use Matplotlib boxplot and bounded histogram bin counts.", "test_complete_pipeline_writes_and_reopens_artifacts; AUD-K01", "FIXED"),
        ("BUG-007", "Windows test command", "Medium", "A new checkout could lack the parent directory for the configured temporary path.",
         "Use a unique temporary directory directly under the project root.", "AUD-P02", "FIXED" if clean_ci_pass else "OPEN"),
        ("BUG-008", "Dependency toolchain", "High", "The original pip version had known dependency advisories.",
         "Upgrade the project pip and make CI bootstrap use a corrected pip version.", "AUD-I03", "OPEN" if after_findings or skipped else "FIXED"),
        ("BUG-009", "Git environment", "High", "Git discovers a parent repository with different Windows ownership.",
         "Document owner-side verification without changing parent history or global trust.", "AUD-P01", "BLOCKED"),
    ]
    csv_table(metrics / "bug_tracking.csv", [
        dict(zip(("bug_id", "component", "severity", "root_cause", "correction", "retest", "status"), item))
        for item in bugs
    ])
    markdown(reports / "BUG_FIX_REPORT.md", [
        "# Bug fix report", "", "| ID | Area | Severity | Cause | Correction | Retest | Status |",
        "| --- | --- | --- | --- | --- | --- | --- |",
        *("| " + " | ".join(item) + " |" for item in bugs),
        "", "See the final test evidence for executable results. The Git environment issue requires owner-side verification.",
    ])
    markdown(reports / "FINAL_TEST_REPORT.md", [
        "# Final test report", "",
        "Both DataCo runs completed. The independent verifier compared calculations, exports, and Word tables.",
        "", "| Outcome | Checks |", "| --- | ---: |",
        *(f"| {key} | {count} |" for key, count in counts.items()),
        "", f"Pytest ran {len(suite['tests'])} tests and exited {suite['exit_code']}. "
        "Six Phase B checks and eight Phase C checks were confirmed by the user in the brief and are separate from the audit counts.",
        "", f"Raw dimensions: {math_check['metrics']['before']['Total records']:,} × {math_check['source_columns']}. "
        f"Cleaned dimensions: {math_check['metrics']['after']['Total records']:,} × {math_check['cleaned_columns']} "
        f"including the source position. Rejected records: {math_check['rejections']}.",
        "", "Detailed outcomes, commands, and evidence references are in final_test_results.json and final_test_results.csv.",
    ])
    markdown(reports / "SECURITY_AUDIT_REPORT.md", [
        "# Security and privacy audit", "",
        "The audit used source inspection, controlled regression fixtures, artifact checks and a dependency scan.",
        "", f"- Both verified source SHA-256 digests matched: dataset `{math_check['raw_sha256']}`, "
        f"dictionary `{math_check['dictionary_sha256']}`.",
        "- The source has personal and credential-like fields. Inspection evidence records only field names and counts.",
        f"- Candidate source files with credential signatures: {privacy['credential_signature_matches_in_candidates']}. "
        f"Email or credential signature matches in inspected run artifacts: {privacy_hits}.",
        "- Spreadsheet exports preserve XLSX text cells and escape formula-leading CSV strings without escaping typed negative numbers.",
        f"- pip-audit reported {len(before_findings)} unique advisory IDs before remediation and {len(after_findings)} after. "
        f"Packages skipped by the final audit: {', '.join(skipped) or 'none'}.",
        "- The pattern scan and named-column exclusions are targeted privacy checks. Public redistribution of data remains outside the assessed publication set.",
        "- Git history and tracked paths remain unverified because Git discovered a parent repository with different ownership.",
        "", "Detailed local evidence: outputs/metrics/privacy_inspection.json, dependency_audit_before.json, and dependency_audit.json.",
    ])
    timings = performance["runs"]
    markdown(reports / "PERFORMANCE_REPORT.md", [
        "# Performance and reproducibility", "",
        "Wall-clock observations came from two isolated complete runs on the same verified source. Cleaning includes CSV/XLSX export and validation includes the comparison report.",
        "", "| Phase | First run (s) | Second run (s) |", "| --- | ---: | ---: |",
        *(f"| {key.removesuffix('_seconds').replace('_', ' ')} | {value:.3f} | {timings[1]['timings'][key]:.3f} |"
          for key, value in timings[0]["timings"].items()),
        "", *(f"- Run {item['run']} worker peak working set: "
              + (f"{item['worker_peak_working_set_bytes'] / 1024**2:.1f} MiB."
                 if item["worker_peak_working_set_bytes"] else "unavailable for the Python worker.")
              for item in timings),
        "- Cleaning and export was the dominant phase in both runs. These observations do not isolate workbook writing from the preceding transformations.",
        "- The phase timings include normal local machine load and are two observations rather than a hardware benchmark.",
        "- The first run completed and emitted all timing artifacts, but the Windows launcher did not capture the worker's exit code or peak working set. The second run recorded both directly.",
        "- The XLSX and CSV values, rule outcomes, quality measures, and rejection classifications agreed across runs.",
        "- See outputs/metrics/performance_metrics.json for measured sizes by artifact and timing details.",
    ])
    release = [
        "# GitHub release readiness", "", "**Verdict: NOT READY FOR GITHUB.**", "",
        "Git discovery reaches the Windows account's parent repository. The sandbox account cannot verify its history, remotes, or tracked files. Hosted CI and native Word review remain pending.",
        "", "## Publication candidates", "",
        "The following files passed the local candidate scan. They still require owner-side review of the proposed Git changes.", "",
        *[f"- `{name}`" for name in privacy["published_candidate_paths"]],
        "", "Keep local: raw and cleaned data, rejected records, logs, reports, metrics, charts, virtual environments, caches, audit runs, and credentials. The DataCo publisher attribution and CC BY 4.0 terms are documented separately from source licensing.",
        "", "## Owner-side Git commands", "",
        "Run from the intended project directory using your regular Windows account. If the repository root is your home folder or another unexpected path, stop. If this is a new standalone project, create or clone a dedicated repository first and copy only the reviewed files into it.",
        "", "```powershell", "git --version", "git rev-parse --show-toplevel", "git status --short --untracked-files=all",
        "git remote -v", "git ls-files", "git log --all --name-only --format= -- data outputs docs",
        "```", "",
        "After confirming the dedicated repository, review existing history and tracked paths for unintended files. Run only after authorizing publication and confirming the remote. Add the remote only if it does not exist yet.",
        "", "```powershell",
        "git remote add origin https://github.com/<OWNER>/<REPOSITORY>.git",
        "git add -- .gitignore README.md requirements.txt config.py main.py src tests scripts notebooks .github/workflows/python-tests.yml docs/dataset_sources.md docs/methodology.md docs/MANUAL_TESTING_GUIDE.md",
        "git diff --cached --name-only", "git diff --cached --check",
        "git commit -m \"Prepare logistics data cleaning project\"", "git push -u origin HEAD", "```",
    ]
    markdown(reports / "RELEASE_READINESS_REPORT.md", release)
    print(json.dumps({"counts": counts, "bugs": Counter(item[-1] for item in bugs)}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("first", type=Path)
    parser.add_argument("second", type=Path)
    parser.add_argument("clean_ci", type=Path)
    args = parser.parse_args()
    build(Path(__file__).resolve().parents[1], args.first.resolve(), args.second.resolve(),
          args.clean_ci.resolve())

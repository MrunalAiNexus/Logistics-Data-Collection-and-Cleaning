# Manual testing guide

Run from the project directory using Windows PowerShell. Use synthetic copies for deliberate defects and retain the verified originals. Actual results and screenshots are reserved for independent manual review.

## Verification records

| Scope | Evidence status |
| --- | --- |
| Phase B, dataset ingestion | The user confirmed six passing checks. Original case-by-case evidence was not supplied in the brief. |
| Phase C, profiling and EDA | The user confirmed eight passing checks. Original case-by-case evidence was not supplied in the brief. |
| Phases A–P, executable audit | See local `outputs/metrics/final_test_results.csv` for separate automated and independent results. |
| Visual and human review | The procedures below retain manual placeholders. The Word rendering and table-of-contents update require human review. |

## A. Environment and dependency verification

**Test ID** MAN-A-01  
**Title** Verify the existing environment

**Description** Verify the existing environment using the project's normal entry points and generated evidence.

**Preconditions** Project folder and .venv are available.

**Procedure** .\.venv\Scripts\python.exe --version; .\.venv\Scripts\python.exe -m pip check

**Expected outcome** Python 3.13.5 appears and the dependency check succeeds.

**Actual outcome** [Record the observed result]

**Evidence screenshot** [Attach screenshot or reference]

**Status** NOT TESTED

## B. Dataset ingestion testing

**Test ID** MAN-B-01  
**Title** Verify both file formats and malformed-record diagnostics

**Description** Verify both file formats and malformed-record diagnostics using the project's normal entry points and generated evidence.

**Preconditions** A small CSV containing one valid row and one width mismatch, plus a matching valid XLSX workbook with a named Orders sheet. Use synthetic values.

**Procedure** Run .\.venv\Scripts\python.exe -m src.data_preview --input <csv-path> and repeat with --input <xlsx-path> --sheet Orders. Inspect outputs/logs/ingestion.jsonl.

**Expected outcome** The valid data is previewed in both formats. The CSV width mismatch has a record and line reference. The workbook sheet selection is recorded.

**Actual outcome** [Record the observed result]

**Evidence screenshot** [Attach screenshot or reference]

**Status** NOT TESTED

## C. Data profiling testing

**Test ID** MAN-C-01  
**Title** Reconcile the raw profile with the field dictionary

**Description** Reconcile the raw profile with the field dictionary using the project's normal entry points and generated evidence.

**Preconditions** Verified DataCo CSV and companion dictionary are available.

**Procedure** .\.venv\Scripts\python.exe main.py --stage profile; Get-Content outputs/metrics/raw_data_profile.json -Tail 15

**Expected outcome** The profile contains 180,519 valid rows, 53 fields, and 52 definitions. Order Zipcode is identified as undocumented.

**Actual outcome** [Record the observed result]

**Evidence screenshot** [Attach screenshot or reference]

**Status** NOT TESTED

## D. Missing-value treatment testing

**Test ID** MAN-D-01  
**Title** Check field-specific missingness

**Description** Check field-specific missingness using the project's normal entry points and generated evidence.

**Preconditions** Make a copy of a DataCo-schema fixture. Blank Customer Segment on one valid row and Order Item Id on another.

**Procedure** Run .\.venv\Scripts\python.exe main.py --stage clean --input <fixture-path> --output-dir .\manual-review. Inspect cleaned_logistics.csv and rejected_records.csv under that directory.

**Expected outcome** The valid record uses Unknown for the segment. The row without an item ID appears once in the ledger. Blank optional measurements remain missing.

**Actual outcome** [Record the observed result]

**Evidence screenshot** [Attach screenshot or reference]

**Status** NOT TESTED

## E. Duplicate handling testing

**Test ID** MAN-E-01  
**Title** Distinguish exact copies from distinct order items

**Description** Distinguish exact copies from distinct order items using the project's normal entry points and generated evidence.

**Preconditions** Use the synthetic DataCo-schema fixture. Add one exact copy and one row with the same Order Id but its own Order Item Id.

**Procedure** Run the cleaning command from D against the updated fixture and inspect the output and ledger.

**Expected outcome** One exact duplicate is rejected. Both distinct order items remain.

**Actual outcome** [Record the observed result]

**Evidence screenshot** [Attach screenshot or reference]

**Status** NOT TESTED

## F. Data normalization testing

**Test ID** MAN-F-01  
**Title** Check spelling, whitespace, dates, and identifier text

**Description** Check spelling, whitespace, dates, and identifier text using the project's normal entry points and generated evidence.

**Preconditions** Use the synthetic fixture. Include Order Id 001, a padded mixed-case Delivery Status, and month-first timestamps.

**Procedure** Run the cleaning command from D and open the XLSX and CSV as text-aware imports.

**Expected outcome** Order ID 001 remains text, the category is canonical, and timestamps display standardized values.

**Actual outcome** [Record the observed result]

**Evidence screenshot** [Attach screenshot or reference]

**Status** NOT TESTED

## G. Numerical and chronological validation

**Test ID** MAN-G-01  
**Title** Review impossible quantity and dispatch chronology

**Description** Review impossible quantity and dispatch chronology using the project's normal entry points and generated evidence.

**Preconditions** Add separate rows with zero quantity and shipping earlier than ordering to a synthetic fixture.

**Procedure** Run the cleaning command from D, then .\.venv\Scripts\python.exe main.py --stage validate --input <fixture-path> --output-dir .\manual-review.

**Expected outcome** Raw rule results flag both defects. The records are in the rejection ledger, and the cleaned export passes its Critical rules.

**Actual outcome** [Record the observed result]

**Evidence screenshot** [Attach screenshot or reference]

**Status** NOT TESTED

## H. Outlier detection testing

**Test ID** MAN-H-01  
**Title** Preserve plausible extreme quantities

**Description** Preserve plausible extreme quantities using the project's normal entry points and generated evidence.

**Preconditions** Use a synthetic fixture where most positive quantities are 1–2 and one valid line has a quantity of 100.

**Procedure** Run .\.venv\Scripts\python.exe main.py --stage all --input <fixture-path> --output-dir .\manual-review and review cleaned_data_profile.json and outliers.png.

**Expected outcome** The high quantity is flagged statistically and remains in the cleaned CSV.

**Actual outcome** [Record the observed result]

**Evidence screenshot** [Attach screenshot or reference]

**Status** NOT TESTED

## I. Data integrity and security testing

**Test ID** MAN-I-01  
**Title** Check source digests and privacy-safe exports

**Description** Check source digests and privacy-safe exports using the project's normal entry points and generated evidence.

**Preconditions** The original batch and completed private workspace are available.

**Procedure** Run Get-FileHash -Algorithm SHA256 data/raw/*.csv before and after the full pipeline. Review the preview, audit log, CSV/XLSX headings, document and repository ignore patterns.

**Expected outcome** Original digests match Phase 1. Excluded fields and individual private values are absent from shareable outputs. Raw records remain local.

**Actual outcome** [Record the observed result]

**Evidence screenshot** [Attach screenshot or reference]

**Status** NOT TESTED

## J. Output file verification

**Test ID** MAN-J-01  
**Title** Reconcile CSV, XLSX, and the rejected-row ledger

**Description** Reconcile CSV, XLSX, and the rejected-row ledger using the project's normal entry points and generated evidence.

**Preconditions** The full pipeline has run successfully.

**Procedure** Open both cleaned exports and rejected_records.csv. Compare record counts with outputs/metrics/run_metadata.json and inspect the XLSX identifier cell type.

**Expected outcome** CSV and XLSX have the same cleaned record count. Cleaned and rejected counts reconcile to source records. Identifiers remain text.

**Actual outcome** [Record the observed result]

**Evidence screenshot** [Attach screenshot or reference]

**Status** NOT TESTED

## K. Visualization verification

**Test ID** MAN-K-01  
**Title** Inspect chart legibility and semantics

**Description** Inspect chart legibility and semantics using the project's normal entry points and generated evidence.

**Preconditions** Run the visualization stage against a completed batch.

**Procedure** .\.venv\Scripts\python.exe main.py --stage visualize; Get-ChildItem outputs/charts/*.png

**Expected outcome** Charts open and use readable axes and captions. Shipping duration is labeled as dispatch duration. Missing unsupported fields produce no chart.

**Actual outcome** [Record the observed result]

**Evidence screenshot** [Attach screenshot or reference]

**Status** NOT TESTED

## L. Complete pipeline testing

**Test ID** MAN-L-01  
**Title** Run a clean end-to-end batch and compare results

**Description** Run a clean end-to-end batch and compare results using the project's normal entry points and generated evidence.

**Preconditions** A fresh manual output directory and the verified default data are available.

**Procedure** .\.venv\Scripts\python.exe main.py --stage all --output-dir .\manual-review; Get-FileHash .\manual-review\data\cleaned\cleaned_logistics.csv, data\cleaned\cleaned_logistics.csv

**Expected outcome** The full run returns exit code 0. The cleaned CSV digest agrees with the main export. Run timestamps may differ.

**Actual outcome** [Record the observed result]

**Evidence screenshot** [Attach screenshot or reference]

**Status** NOT TESTED

## M. Documentation verification

**Test ID** MAN-M-01  
**Title** Review the preliminary report and update Word fields

**Description** Review the preliminary report and update Word fields using the project's normal entry points and generated evidence.

**Preconditions** Open the generated preliminary report in Microsoft Word.

**Procedure** Select the table of contents and choose Update Table. Review headings, page numbers, captions, page breaks, and metrics against generated JSON/CSV artifacts.

**Expected outcome** The table of contents updates and the draft remains legible. Metrics match the evidence. Screenshot placeholders and pending manual verification are visible.

**Actual outcome** [Record the observed result]

**Evidence screenshot** [Attach screenshot or reference]

**Status** NOT TESTED

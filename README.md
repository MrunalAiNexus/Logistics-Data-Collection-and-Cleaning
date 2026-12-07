# Data Collection and Cleaning Strategies in Logistics

This Week 1 academic project will use Python to collect, profile, clean, and validate public logistics data. It will measure changes to data quality, account for rejected records, and document the results from a reproducible run.

The project uses the verified DataCo v5 batch. See the [dataset decision and acquisition instructions](docs/dataset_sources.md).

## Setup

Use Python 3.11 or later. From this project directory, create a virtual environment and install the dependencies. PowerShell commands below use Python 3.13, the version inspected for this project. Use the matching installed version selector if needed.

### Windows PowerShell

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade 'pip>=26.2'
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip check
```

### macOS or Linux

```bash
python3 -m venv .venv
.venv/bin/python -m pip install --upgrade 'pip>=26.2'
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m pip check
```

## Workspace

Phase 1 verified Python 3.13.5 on Windows. All eight direct dependencies imported successfully and `pip check` found no broken requirements.

| Package | Verified version |
| --- | --- |
| pandas | 3.1.2 |
| numpy | 2.5.5 |
| matplotlib | 3.11.2 |
| seaborn | 0.13.2 |
| requests | 2.34.2 |
| openpyxl | 3.1.5 |
| python-docx | 1.2.0 |
| pytest | 9.2.0 |

| Directory | Purpose |
| --- | --- |
| `data/raw/` | Original source files |
| `data/interim/`, `data/cleaned/`, `data/rejected/` | Intermediate, cleaned, and quarantined data |
| `src/`, `tests/`, `notebooks/` | Pipeline modules, Pytest fixtures and tests, and exploratory notebook |
| `outputs/charts/`, `outputs/logs/`, `outputs/metrics/`, `outputs/reports/` | Generated evidence and reports |
| `docs/` | Dataset sources, methodology, data dictionary, and final academic report |

## Phase 2 ingestion and tests

From the project directory, run the preview with the existing virtual environment. The default input is the verified DataCo CSV. The preview shows the first and last 10 valid rows, columns, observed types, and basic statistics. The JSON Lines audit log is written to `outputs/logs/ingestion.jsonl`.

### Windows PowerShell

```powershell
Get-FileHash -Algorithm SHA256 data/raw/DataCoSupplyChainDataset.csv
.\.venv\Scripts\python.exe -m src.data_preview
Get-FileHash -Algorithm SHA256 data/raw/DataCoSupplyChainDataset.csv
$logisticsTestTemp = ".pytest-logistics-$([guid]::NewGuid().ToString('N'))"
.\.venv\Scripts\python.exe -m pytest -q tests/test_collection.py --basetemp $logisticsTestTemp
```

### macOS or Linux

```bash
shasum -a 256 data/raw/DataCoSupplyChainDataset.csv
.venv/bin/python -m src.data_preview
shasum -a 256 data/raw/DataCoSupplyChainDataset.csv
.venv/bin/python -m pytest -q tests/test_collection.py
```

To preview another file, pass `--input path/to/orders.csv` or `--input path/to/orders.xlsx --sheet Orders`. Use `--measure "Quantity"` to summarize a numeric measurement in a custom input. The default DataCo measurements are configured in `config.py`. See the [ingestion methodology](docs/methodology.md) for how the reader handles malformed records and verifies source integrity.

## Full pipeline

Run tests first to include their current evidence in the preliminary report.

### Windows PowerShell

```powershell
$logisticsTestTemp = ".pytest-logistics-$([guid]::NewGuid().ToString('N'))"
.\.venv\Scripts\python.exe -m pytest -q tests --basetemp $logisticsTestTemp --evidence-dir outputs/metrics
.\.venv\Scripts\python.exe main.py --stage all
```

### macOS or Linux

```bash
.venv/bin/python -m pytest -q tests --evidence-dir outputs/metrics
.venv/bin/python main.py --stage all
```

The PowerShell test commands use a fresh project-local directory to avoid permission errors in the default Windows temporary directory. Generate a new path for each run because pytest may clear the directory passed to `--basetemp`.

Use pip 26.2 or later in this environment. The final dependency audit identified advisories in the older pip installation.

Pass `--input path/to/DataCo.csv` to select a DataCo-schema CSV or XLSX. The XLSX pipeline uses the first worksheet. Use `--output-dir path/to/results` for a separate artifact tree and `--timings` to save phase timings. Call `main.py --help` for the full argument list.

| Stage | Inputs and outputs |
| --- | --- |
| `profile` | Reads and verifies the raw input. Writes profiles and dictionary reconciliation. |
| `clean` | Profiles the input, cleans and validates in memory, writes CSV/XLSX and the rejection ledger, and records the run metadata. |
| `validate` | Verifies the current input and cleaned CSV against that run and writes validation and comparison metrics. |
| `visualize` | Consumes matching validation and quality results and writes PNG charts. |
| `report` | Consumes matching metrics and charts and writes the preliminary DOCX. Test evidence is embedded when present in the selected output tree. |
| `all` | Runs the complete workflow in the listed order. |

### Outputs and review

| Location | Contents |
| --- | --- |
| `data/cleaned/` | `cleaned_logistics.csv` and `cleaned_logistics.xlsx` |
| `data/rejected/` | `rejected_records.csv` with source record positions, rule IDs, and UTC audit times |
| `outputs/metrics/` | Raw and cleaned profiles, rule and comparison results, run metadata, provenance, and pytest execution evidence |
| `outputs/charts/` | 300-DPI diagnostic charts and workflow diagram |
| `outputs/logs/` | Ingestion and complete-pipeline audit logs |
| `docs/` | Data dictionary and `Week_1_Logistics_Data_Collection_and_Cleaning_Report.docx` |

Use the [manual testing guide](docs/MANUAL_TESTING_GUIDE.md) for independent checks. The read-only [notebook](notebooks/logistics_analysis.ipynb) uses generated aggregate evidence and is optional. The pipeline itself requires no Jupyter installation.

The duration charts measure order-to-dispatch time. Receipt timestamps, freight costs, externally verified accuracy, and refresh latency are unavailable. CSV is a text exchange format. Import identifier columns as text in a spreadsheet or use the XLSX, which stores text values explicitly. Update the table of contents in Microsoft Word before submission. If an institution requires legacy DOC, open the DOCX in Word and use **Save As → Word 97–2003 Document**.

The release audit keeps data, generated output, the Word report, and audit evidence local. The GitHub workflow uses synthetic fixtures. The dataset is attributed separately under CC BY 4.0 in [dataset sources](docs/dataset_sources.md). No source-code license has been assigned.

If package installation cannot reach the configured index, retry from a network with access to it. If source downloads fail, use the publisher's browser download or verified acquisition method described in the dataset notes. Keep the downloaded originals under their published names. When a staged command reports missing or outdated evidence, rerun its prerequisites using the same input and output directory.

## Estimated academic effort

| Task | Estimated hours |
| --- | ---: |
| Dataset research and selection | 4 |
| Data collection strategy | 3 |
| Profiling and exploration | 4 |
| Cleaning implementation | 7 |
| Validation | 4 |
| Visualization and comparison | 3 |
| Automated testing | 3 |
| Documentation and review | 6 |
| Total | 34 |

These values are assignment estimates.

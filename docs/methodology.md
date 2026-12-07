# Data collection and ingestion methodology

## Data collection strategies

| Strategy | Logistics use | Phase 2 |
| --- | --- | --- |
| Primary collection | Capture delivery scans, driver observations, or warehouse counts at the source. | Discussed |
| Secondary collection | Reuse a published dataset with documented provenance and licensing. | Implemented with DataCo v5 |
| API-based collection | Request records from an authenticated carrier or logistics platform, tracking pagination and access limits. | Discussed |
| Batch ingestion | Process a complete file at a scheduled or manually triggered interval. | Implemented for CSV and XLSX |
| Real-time collection | Process shipment events as they arrive and account for duplicates and late delivery of messages. | Discussed |
| IoT and GPS | Collect telemetry such as vehicle position and sensor readings with timestamps and device identifiers. | Discussed |
| Warehouse management systems | Use warehouse event exports for receipts, inventory movements, picking, and packing. | Discussed |
| Transportation management systems | Use transport event exports for dispatch, carrier handoff, and shipment milestones. | Discussed |

## Implemented workflow

1. Validate the local input path and format. Read the first Excel worksheet by default or select a sheet by name. The optional `--download` command fetches the configured publisher file, verifies it in temporary storage, and creates the original only if the destination is absent. If publisher access fails, follow the [manual acquisition instructions](dataset_sources.md#download-and-verify).
2. Compute the pre-read SHA-256 and check the configured DataCo digest. Read DataCo with Windows-1252. For other CSVs, validate UTF-8 with optional BOM, then try Windows-1252 if strict decoding fails. Parse CSV fields as text. Excel retains native values and exposes formula expressions as text without evaluating them.
3. Stream rows with Python's CSV reader or OpenPyXL's read-only interface. Keep the original headers and decoded DataCo values, including leading zeros, empty fields, whitespace, and literal missing markers. Each width mismatch adds a JSON Lines audit event with its source record number, physical line range, and widths. The input retains the original record. Invalid CSV quoting ends the run because subsequent record boundaries may be unreliable.
4. Keep only the first and last ten valid records and per-column observations for the preview. Report observed value types and empty-field counts, plus count, minimum, maximum, and mean for configured measurements. Numeric summaries interpret finite values without altering the stream. Direct customer identifiers, contact fields, street and postcode, and coordinates are redacted in the preview. Logs contain diagnostic metadata and exclude row values.
5. Recompute SHA-256 on closing the stream. Fail if the digest differs or cannot be recomputed. An audit event records the two digests, format details, counts, processing duration, and final status. The project keeps the published source files in the ignored raw-data directory.

Excel users should store identifiers as text if their leading zeros are significant. A workbook may encode a numeric value with leading zeros visible only through its display format. The reader preserves its native cell value.

## Phase 2 verification

The DataCo run read 180,519 valid records across 53 columns using Windows-1252. It reported zero malformed records and returned ten rows in each preview sample. The run completed in 3.636 seconds as recorded in the local audit log. Internal checks and independent PowerShell hashes agreed before and after ingestion and matched the Phase 1 SHA-256 digest.

The final Pytest run reported 18 passed and zero failed. Temporary fixtures covered ingestion and integrity failures without touching the DataCo originals. Download tests used mocked HTTP responses. The initial CLI run exposed a file-handler error, which was fixed and covered by a regression test. A Windows fixture also required explicit input bytes to verify preservation of embedded line endings.

## Profiling, cleaning, and validation

The pipeline materializes ingestion in bounded batches before combining them for dataset-wide duplicate detection and quantiles. The raw profile uses the full original schema and computes summaries only. Exact duplicates are surplus copies of complete original rows. Repeated order identifiers can represent valid items, while conflicting order-item identifiers warrant review. Record positions include the input header and reflect malformed records that were skipped by the reader.

Cleaning uses an explicit name map and treats order dates and shipping dates as month-first, timezone-unspecified wall-clock timestamps. All required dates and keys must parse, order-item quantity must be a positive integer, and dispatch cannot precede order placement. Published delivery and shipping-mode categories are canonicalized within their known domains. Signed profit values remain eligible. Nonfinite and out-of-domain optional measurements become missing. No ship or delivery outcomes, finances, or other numeric measurements are imputed. The descriptive customer segment can receive `Unknown`. Statistical outlier flags are retained in the aggregate profiles, and the cleaning decision is based on the applicable domain rules.

The named privacy projection excludes direct customer identifiers, personal and credential-like fields, finer geographic fields, coordinates, and product image links. Rejected records are represented by their source positions and rule identifiers. These references allow local review without copying raw values into an output ledger. CC BY 4.0 requires attribution when sharing the published data or adaptations. Privacy and redistribution decisions require separate review before any publication.

## Quality measurements

| Dimension | Operational measure |
| --- | --- |
| Completeness | Filled eligible cells divided by the number of cells in the common schema. |
| Uniqueness | One minus surplus exact copies divided by records. Repeated order IDs are evaluated separately. |
| Consistency | Chronology violations and values differing from the known canonical categories. |
| Validity | Domain and parse checks, plus a weighted pass fraction across common record-level rules. |
| Integrity | Input digests, output digest provenance, and rejected-record reconciliation. |
| Accuracy | Unverified without independent operational records. |
| Timeliness | Unverified without authoritative collection and update timestamps. |

Comparable business-rule pass rates count rule evaluations across eligible rows. Different row populations and excluded invalid values can change the denominators. There is no composite quality score. The pipeline records shipping days as days and elapsed time as 24-hour intervals. Receipt time, freight, and cross-table checks require fields outside the source.

## Release audit

Two complete runs use separate output directories. The independent verifier recalculates the comparison and outlier thresholds directly from CSV cells, reopens the delivered files, and compares worksheet values after excluding container metadata. Reported performance includes the work to create the artifacts, so the cleaning phase includes export. Test evidence distinguishes local executable checks, the user's prior confirmations, and unresolved visual or repository review.

CSV exports prefix formula-leading text with a literal apostrophe. XLSX stores text as text cells. Timestamp and category profiles group unsupported values under a generic label so a stray value cannot be exposed in a profile. Audit logs and source hashes remain local.

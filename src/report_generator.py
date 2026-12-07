"""Build the preliminary academic report from executed pipeline evidence."""
import json
import platform
from importlib.metadata import version

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Mm, Pt, RGBColor
from src.artifacts import staged_output


def field(paragraph, instruction: str, placeholder: str = "") -> None:
    """Add an updateable Word field with placeholder display text."""
    for tag, value in [("begin", None), ("instruction", instruction),
                       ("separate", None), ("text", placeholder), ("end", None)]:
        run = paragraph.add_run()
        if tag == "instruction":
            node = OxmlElement("w:instrText")
            node.set(qn("xml:space"), "preserve")
            node.text = value
            run._r.append(node)
        elif tag == "text":
            run.text = value
        else:
            node = OxmlElement("w:fldChar")
            node.set(qn("w:fldCharType"), tag)
            run._r.append(node)


def generate_report(layout) -> None:
    """Generate the Word draft using metrics, charts, and recorded test evidence."""
    def read(name):
        return json.loads(layout.metric(name).read_text(encoding="utf-8"))

    metadata = read("run_metadata.json")
    raw = read("raw_data_profile.json")
    quality = read("quality_comparison.json")
    validation = read("validation_report.json")
    charts = read("chart_manifest.json")
    tests_path = layout.metric("test_summary.json")
    tests = read("test_summary.json") if tests_path.is_file() else None
    final_tests = read("final_test_results.json") if layout.metric("final_test_results.json").is_file() else None
    performance = read("performance_metrics.json") if layout.metric("performance_metrics.json").is_file() else None
    document = Document()
    section = document.sections[0]
    section.page_width, section.page_height = Mm(210), Mm(297)
    section.top_margin, section.bottom_margin = Mm(19), Mm(19)
    section.left_margin, section.right_margin = Mm(20), Mm(20)
    section.header.paragraphs[0].text = "WEEK 1  |  LOGISTICS DATA QUALITY"
    footer = section.footer.paragraphs[0]
    footer.alignment = 2
    footer.add_run(("Academic submission" if final_tests else "Preliminary submission") + "  •  ")
    field(footer, " PAGE ")
    style = document.styles["Normal"]
    style.font.name, style.font.size = "Calibri", Pt(11)
    style.paragraph_format.space_after = Pt(7)
    for style_name in ("Title", "Heading 1", "Heading 2"):
        document.styles[style_name].font.color.rgb = RGBColor.from_string("315D87")

    def heading(title):
        document.add_heading(title, 1)

    def paragraph(value):
        document.add_paragraph(value)

    def table(headers, rows):
        grid = document.add_table(rows=1, cols=len(headers))
        grid.style = "Light Shading Accent 1"
        header = grid.rows[0]
        header._tr.get_or_add_trPr().append(OxmlElement("w:tblHeader"))
        for cell, value in zip(header.cells, headers):
            cell.text = value
        for row in rows:
            cells = grid.add_row().cells
            for cell, value in zip(cells, row):
                cell.text = str(value)
        document.add_paragraph()

    def code(value):
        text = document.add_paragraph()
        run = text.add_run(value)
        run.font.name, run.font.size = "Consolas", Pt(9)

    def picture(filename, number, title, caption):
        path = layout.file("outputs/charts", filename)
        document.add_picture(str(path), width=Inches(5.9))
        document.add_paragraph(f"Figure {number}. {title}. {caption}", style="Caption")

    document.add_heading("Data Collection and Cleaning Strategies in Logistics", 0)
    for line in ("Week 1 academic assignment", "Final audit edition" if final_tests else "Preliminary submission draft",
                 "Student  [Student name]", "Institution  [Institution name]", "Submission date  [Date]"):
        paragraph(line)
    document.add_page_break()

    heading("Table of Contents")
    field(document.add_paragraph(), r' TOC \o "1-2" \h \z \u ', "Update this field in Microsoft Word.")
    settings = OxmlElement("w:updateFields")
    settings.set(qn("w:val"), "true")
    document.settings.element.append(settings)
    document.add_page_break()

    heading("Abstract")
    paragraph(f"This project applies reproducible batch ingestion, data quality profiling, and rule-based cleaning "
              f"to {metadata['source_rows']:,} source records in DataCo v5. It exported "
              f"{metadata['cleaned_rows']:,} order lines and accounted for {metadata['rejected_rows']:,} exclusions. "
              "The source digest and generated evidence support traceability. Independent manual verification is pending.")
    heading("Introduction")
    paragraph("Order-line data links products and quantities to operational milestones. Inconsistent keys, timestamps, "
              "and statuses distort comparisons such as dispatch duration and on-time classifications. Provenance, "
              "repeatable transformations, and explicit exceptions make the processed dataset easier to audit.")
    heading("Objectives")
    paragraph("Collect a documented logistics dataset, characterize defects at source, preserve identifying formats, "
              "apply field-specific cleaning, verify dispatch business rules, and measure the effect on data quality.")
    heading("Dataset Research and Selection")
    paragraph("DataCo v5 was selected for its single order-item table, documented shipping modes, dispatch fields, "
              "and CC BY 4.0 license. Olist offers freight and customer receipt data through related tables under "
              "CC BY-NC-SA 4.0. UCI Online Retail II supplies useful invoice data and lacks comparable dispatch milestones. "
              "The DataCo publisher endpoint returned HTTP 403 in the acquisition environment and the verified files "
              "were fetched from a mirror whose bytes matched independently recorded digests.")
    heading("Data Collection Strategies")
    table(["Strategy", "Application"], [
        ("Secondary batch data", "Implemented. Verified CSV and XLSX inputs are ingested using the shared reader."),
        ("Primary data", "Collect operational observations at dispatch scans or inventory counts."),
        ("API acquisition", "Carrier API responses require authentication, pagination, and rate handling."),
        ("Real-time events", "Event consumers must handle late arrivals and duplicate events."),
        ("IoT and GPS", "Location and telemetry streams require calibration and timestamp metadata."),
        ("WMS and TMS", "Warehouse and transport systems provide related inventory and dispatch events."),
    ])
    paragraph("Direct publisher download is available as a separate checksum-gated command. The executed pipeline used the local verified batch.")
    heading("System Requirements")
    packages = ("pandas", "numpy", "matplotlib", "seaborn", "requests", "openpyxl", "python-docx", "pytest")
    paragraph(f"Python {platform.python_version()} on {platform.system()} {platform.release()}. "
              "The existing virtual environment provided " + ", ".join(f"{name} {version(name)}" for name in packages) + ".")
    heading("Workflow Architecture")
    picture("workflow.png", 1, "Data quality workflow",
            "The source is verified before ingestion, and each downstream stage consumes the evidence of the previous stage.")
    heading("Dataset Description and Data Dictionary")
    paragraph(f"The input contains {raw['column_count']} columns and {raw['dictionary']['entries']} published field definitions. "
              f"Unmatched input fields: {', '.join(raw['dictionary']['unmatched_source_fields']) or 'none'}. "
              "The dataset is at order-item grain. The companion data dictionary maps every source column to its export name, type, "
              "and required status. This table highlights the fields used in the central logistics rules.")
    table(["Field", "Type", "Rule"], [
        ("order_id", "Text", "Required digits. Repetition can represent distinct items."),
        ("order_item_id", "Text", "Required digits and unique after duplicate review."),
        ("order_date / shipping_date", "Timestamp", "Required, parseable and ordered."),
        ("order_item_quantity", "Integer", "Required positive whole units."),
        ("delivery_status / shipping_mode", "Category", "Labels must match source-defined domains."),
        ("days_for_shipping_real", "Nullable integer", "Nonnegative whole days when available."),
    ])
    heading("Exploratory Data Analysis")
    paragraph("CSV fields were read as text before interpretation. Missingness includes empty or whitespace-only cells. "
              "Exact duplicates compare original source fields. Business-key counts use order and item identifiers.")
    table(["Field", "Missing", "Unique", "Whitespace"], [
        (column["column"], column["missing"], column["unique"], column["whitespace"])
        for column in raw["columns"] if not column["private"]
    ])
    heading("Data Cleaning Methodology")
    operations = metadata["operations"]
    methods = [
        ("Missingness and whitespace", "Empty and padded values affect completeness and matching. Trim text and retain "
         "unsupported missing measurements. Use Unknown for customer segment where absent and reject missing mandatory keys.",
         'values.str.strip().replace("", pd.NA)  # preserve absent values',
         f"{operations['whitespace_fields_trimmed']:,} whitespace-bearing fields were trimmed. "
         "Mean, median and mode were reserved for values with domain justification. Their use here would obscure unknown operational or financial facts."),
        ("Exact and business-key duplicates", "Compare all raw fields before privacy projection, keep the first exact row "
         "and review item conflicts independently of legitimate repeated orders.",
         "duplicates = raw.duplicated()  # compare complete original records",
         f"{operations['exact_duplicate']:,} surplus exact rows detected and "
         f"{metadata['business_keys']['repeated_order_ids']:,} repeated order IDs investigated."),
        ("Schema and type normalization", "Normalize labels to snake_case and keep an explicit alias map for timestamps. "
         "Keep digit identifiers as text and use nullable types so absent values survive export.",
         'mapping = column_mapping(raw.columns)  # preserve the naming audit',
         f"{len(metadata['column_mapping'])} mappings recorded and {operations['privacy_columns_excluded']} privacy or link fields excluded."),
        ("Timestamp parsing and chronology", "Parse month-first timestamps and then test whether shipping precedes ordering. "
         "Impossible records are quarantined. No time zone is inferred.",
         'shipping.lt(order)  # a negative elapsed interval violates chronology',
         f"{operations['shipping_before_order']:,} source rows flagged for inverted chronology."),
        ("Numerical conversion and domain checks", "Parse finite measurements and validate quantities, days, discount rates, "
         "and binary indicators. Signed profits remain valid. Invalid optional measurements become missing. No currency conversion is applied.",
         "numeric.where(np.isfinite(numeric))  # exclude infinities from measurements",
         f"{sum(value for key, value in operations.items() if key.endswith('_set_missing')):,} invalid optional measurements set missing."),
        ("Category normalization", "Compare trimmed case-folded labels against a documented domain. Ambiguous values on "
         "mandatory fields are reviewed through the rejection ledger.",
         "values.str.casefold().map(allowed_labels)  # map known equivalents",
         f"{sum(value for key, value in operations.items() if key.startswith('unknown_') and '_filled_' not in key):,} unsupported required category values flagged."),
        ("Outlier review and exclusions", "Use IQR fences and three-sigma diagnostics on suitably symmetric data. A statistical "
         "flag alone leaves the record in the eligible dataset. Record each excluded source position with its rule IDs.",
         "lower, upper = q1 - 1.5 * iqr, q3 + 1.5 * iqr  # screening fences",
         f"{metadata['rejected_rows']:,} source records have ledger entries. Review flagged extremes against operational records before judging accuracy."),
    ]
    for title, rationale, snippet, outcome in methods:
        document.add_heading(title, 2)
        paragraph(rationale)
        code(snippet)
        paragraph(outcome)
    heading("Logistics Data Quality Challenges")
    paragraph("This dataset supports checking missing fields, timestamp ordering, duplicate patterns, inconsistent statuses, "
              "and manual-entry symptoms such as whitespace. Industry systems must also address GPS drift, incompatible WMS and TMS "
              "identifiers, delayed updates, inconsistent units, privacy exposure, and synchronization across carriers. "
              "Those operational mechanisms require evidence beyond this extract.")
    heading("Data Validation and Integrity")
    paragraph(f"Verified source SHA-256 {metadata['source_sha256']}. "
              f"Record reconciliation: {metadata['source_rows']:,} source = {metadata['cleaned_rows']:,} cleaned "
              f"+ {metadata['rejected_rows']:,} rejected. A rule may be inapplicable where the source lacks a measurement or related table.")
    grouped = {}
    for rule in validation:
        key = (rule["severity"], rule["status"])
        grouped[key] = grouped.get(key, 0) + 1
    table(["Severity", "Outcome", "Rules"], [(severity, status, count) for (severity, status), count in sorted(grouped.items())])
    heading("Before-and-After Comparison")
    table(["Metric", "Before", "After", "Change"], [
        (row["metric"], row["before"], row["after"], row["change"]) for row in quality
    ])
    paragraph("Completeness uses the same eligible column set before and after. Uniqueness counts surplus exact rows. "
              "The validation pass rate weights comparable record-level checks by the number evaluated. Count changes also "
              "reflect exclusions. A higher rate cannot establish real-world accuracy or timeliness.")
    for number, chart in enumerate(charts, 2):
        picture(chart["file"], number, chart["title"], chart["interpretation"])
    heading("Software Testing")
    if tests:
        stop = tests["counts"]
        paragraph(f"Automated execution recorded {stop.get('passed', 0)} passed, {stop.get('failed', 0)} failed, "
                  f"and {stop.get('skipped', 0)} skipped. Manual and independent audit procedures are pending.")
        table(["Test", "Expected", "Actual", "Status"], [
            (item["title"], item["expected"], item["actual"], item["status"]) for item in tests["tests"]
        ])
    else:
        paragraph("No automated test evidence file was available when this copy was generated. Manual verification is pending.")
    if final_tests:
        document.add_heading("Final audit", 2)
        counts = final_tests["counts"]
        table(["Outcome", "Checks"], list(counts.items()))
        paragraph("Phases B and C include six and eight user-confirmed checks, respectively. Those confirmations are "
                  "historical context and are separate from the executable audit counts.")
        paragraph("Regression fixes protect spreadsheet exports, bound numeric and timestamp conversions, preserve previous "
                  "artifacts on interrupted writes, aggregate unexpected labels, and isolate CI tests from private data.")
        paragraph("The privacy review used aggregate-only reporting. Raw and derived local files are excluded from the "
                  "publication list. Git history and rendered Word layout remain subject to the audit findings.")
    if performance:
        document.add_heading("Measured pipeline performance", 2)
        names = list(performance["runs"][0]["timings"])
        table(["Phase", "First run (s)", "Second run (s)"], [
            (name.removesuffix("_seconds").replace("_", " ").capitalize(),
             *(round(run["timings"][name], 3) for run in performance["runs"])) for name in names
        ])
        paragraph("Timings are wall-clock measurements. Cleaning includes export, validation includes comparison, and "
                  "the two runs used separate output directories. See the performance report for memory limitations.")
    heading("Results and Discussion")
    summary = {row["metric"]: row for row in quality}
    for metric in ("Completeness (%)", "Uniqueness (%)", "Validation pass rate (%)"):
        item = summary[metric]
        paragraph(f"{metric} moved from {item['before']:.6f} to {item['after']:.6f}. "
                  f"The measured change was {item['change']:+.6f} percentage points.")
    paragraph("The file is more directly usable for dispatch analysis because keys, quantities, labels, and timestamps have "
              "documented formats and rule outcomes. The rejected-record ledger enables follow-up without redistributing personal data.")
    heading("Limitations")
    paragraph("The publisher extract does not provide authoritative receipt timestamps, verified freight prices, or independent "
              "system records for referential checks. Time zones, source update latency, and real-world accuracy remain unverified. "
              "Excel may display formatted numeric identifiers differently from their stored values. Import cleaned CSV identifiers "
              "as text. The XLSX export stores text as literal cells.")
    heading("Future Scope")
    paragraph("Extend acquisition to paginated API ingestion, incremental ETL, real-time monitoring, cross-system reconciliation, "
              "automatic drift checks, and cloud processing once suitable authenticated operational sources are available.")
    heading("Conclusion")
    paragraph("The workflow demonstrates how profiling, semantics-based transformations, business validation, and provenance "
              "checks support reproducible logistics analysis. The evidence is ready for the planned independent manual review.")
    heading("References")
    for source in (
        "Constante, F., Silva, F., and Pereira, A. (2019). DataCo SMART Supply Chain for Big Data Analysis, v5. Mendeley Data. https://doi.org/10.17632/8gx2fvg2k6.5",
        "Olist. Brazilian E-Commerce Public Dataset. https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce",
        "Chen, D. (2012). Online Retail II. UCI Machine Learning Repository. https://doi.org/10.24432/C5CG6D",
        "Python Software Foundation. CSV File Reading and Writing. https://docs.python.org/3/library/csv.html",
        "pandas. Working with missing data. https://pandas.pydata.org/docs/user_guide/missing_data.html",
        "python-docx documentation. https://python-docx.readthedocs.io/en/latest/",
    ):
        paragraph(source)
    heading("Appendix")
    code("data/{raw,interim,cleaned,rejected}\nsrc/  tests/  notebooks/  docs/\noutputs/{charts,logs,metrics,reports}\nmain.py  config.py  requirements.txt  README.md")
    code(r".\.venv\Scripts\python.exe main.py --stage all")
    code(
        "$logisticsTestTemp = \".pytest-logistics-$([guid]::NewGuid().ToString('N'))\"" + "\n"
        r".\.venv\Scripts\python.exe -m pytest -q tests --basetemp $logisticsTestTemp"
        " --evidence-dir outputs/metrics"
    )
    table(["Before-cleaning measure", "Count", "Mean", "IQR flags"], [
        (column["column"], int(column["statistics"].get("count", 0)),
         round(column["statistics"].get("mean", 0), 3), column["outliers"]["iqr_count"])
        for column in raw["columns"] if "statistics" in column
    ])
    paragraph("Automated test evidence is stored in outputs/metrics/test_summary.json and test_summary.csv. "
              "See the Software Testing section for the captured execution outcomes.")
    paragraph("[Evidence placeholder — terminal output and checksum verification. Manual capture pending.]")
    paragraph("[Evidence placeholder — independent inspection of chart, XLSX, and Word rendering. Manual capture pending.]")
    path = layout.file("docs", "Week_1_Logistics_Data_Collection_and_Cleaning_Report.docx")
    with staged_output(path) as staged:
        document.save(staged)

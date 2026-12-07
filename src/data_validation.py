"""Dataset and business-rule validation with explicit applicability."""
import pandas as pd

from src.data_cleaning import CATEGORIES, DATE_FIELDS, IDS, NUMERIC, REQUIRED, domain_invalid, parse_date, parse_numbers


def validate_data(frame: pd.DataFrame, *, integrity: bool | None, original_duplicates=None) -> list[dict]:
    """Evaluate applicable records for each rule and retain severity and denominators."""
    results = []

    def add(rule, description, severity, evaluated, failed, action):
        results.append({
            "rule_id": rule, "description": description, "severity": severity,
            "records_evaluated": evaluated, "records_passed": evaluated - failed,
            "records_failed": failed, "status": ("not_applicable" if not evaluated else
                                                "failed" if failed else "passed"),
            "corrective_action": action,
        })

    def check(rule, description, severity, evaluated, failed, action):
        add(rule, description, severity, int(evaluated.sum()), int((evaluated & failed.fillna(False)).sum()), action)

    rows = len(frame)
    available = set(frame)
    missing = set(REQUIRED) - available
    add("SCHEMA", "Required DataCo columns are present", "Critical", len(REQUIRED), len(missing),
        f"Supply required columns: {', '.join(sorted(missing))}." if missing else "Keep the DataCo schema.")
    add("NONEMPTY", "Dataset contains order-item records", "Critical", 1, int(rows == 0),
        "Review exclusions and input availability.")
    add("INTEGRITY", "Verified source digest matches the recorded input", "Critical",
        int(integrity is not None), int(integrity is False), "Reacquire or verify the source file.")
    all_rows = pd.Series(True, index=frame.index)
    add("EXACT_DUPLICATES", "Exact duplicate records", "Critical", rows,
        int(frame.duplicated().sum()) if original_duplicates is None else original_duplicates,
        "Audit surplus exact copies.")
    for name in IDS:
        if name in frame:
            values = frame[name].astype("string").str.strip()
            check(name.upper(), f"{name} is present and contains only digits", "Critical", all_rows,
                  ~values.str.fullmatch(r"[0-9]+", na=False), "Review or quarantine invalid identifiers.")
            if name == "order_item_id":
                present = values.notna() & values.ne("")
                check("ITEM_KEY", "Order-item identifier uniqueness", "Critical", present,
                      values.duplicated(keep=False), "Investigate conflicting order-item records.")
    parsed_dates = {}
    for name in DATE_FIELDS:
        if name in frame:
            values = frame[name]
            dates = values if pd.api.types.is_datetime64_any_dtype(values) else parse_date(values.astype("string").str.strip())
            parsed_dates[name] = dates
            check(name.upper(), f"{name} contains a supported timestamp", "Critical", all_rows,
                  dates.isna(), "Review missing or invalid timestamps.")
    if len(parsed_dates) == 2:
        order, shipment = (parsed_dates[name] for name in DATE_FIELDS)
        check("CHRONOLOGY", "Dispatch follows or equals order time", "Critical",
              order.notna() & shipment.notna(), shipment.lt(order), "Investigate negative dispatch durations.")
    for name, labels in CATEGORIES.items():
        if name in frame:
            allowed = {label.casefold() for label in labels}
            check(name.upper(), f"{name} has a recognized label", "Critical", all_rows,
                  ~frame[name].astype("string").str.strip().str.casefold().isin(allowed),
                  "Verify the original status or shipping mode.")
    for name in sorted(NUMERIC & available):
        values = frame[name].astype("string").str.strip()
        if name in {"product_status", "late_delivery_risk"}:
            values = values.replace({"True": "1", "False": "0"})
        present = (values.notna() & values.ne("")).fillna(False)
        numeric = parse_numbers(values)
        mandatory = name == "order_item_quantity"
        check(name.upper(), f"{name} is numeric and within its documented domain", "Critical" if mandatory else "Warning",
              all_rows if mandatory else present, numeric.isna() | domain_invalid(name, numeric),
              "Review source measurement and retain missingness when unsupported.")
    for name in frame:
        text = frame[name].astype("string")
        blanks = text.isna() | text.str.strip().eq("").fillna(False)
        add(f"MISSING_{name.upper()}", f"Missing values in {name}", "Informational", rows,
            int(blanks.sum()), "Review completeness against field purpose.")
    for rule, description in {
        "RECEIPT_DURATION": "Customer receipt chronology and duration",
        "FREIGHT_AMOUNT": "Nonnegative freight cost and consistent currency",
        "REF_INTEGRITY": "Referential integrity across operational tables",
        "UNITS_CROSS_SOURCE": "Unit consistency across independently sourced measurements",
    }.items():
        add(rule, description, "Informational", 0, 0, "Additional authoritative source fields are required.")
    return results

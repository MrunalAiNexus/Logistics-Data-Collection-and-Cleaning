"""Aggregate data-quality diagnostics for the DataCo order-line dataset."""
import pandas as pd

from src.data_cleaning import (
    CATEGORIES, DATE_FIELDS, IDS, NUMERIC, PRIVATE, column_mapping, domain_invalid,
    parse_date, parse_numbers,
)


def outlier_statistics(values: pd.Series) -> dict:
    """Compute IQR fences and use a three-sigma diagnostic for roughly symmetric data."""
    values = values.dropna()
    if len(values) < 4:
        return {"iqr_count": 0, "iqr_lower": None, "iqr_upper": None, "z_count": None}
    lower, upper = values.quantile([0.25, 0.75]).tolist()
    spread = upper - lower
    low, high = lower - 1.5 * spread, upper + 1.5 * spread
    std = values.std(ddof=0)
    z_count = None
    if len(values) >= 30 and std > 0 and abs(values.skew()) <= 1:
        z_count = int(((values - values.mean()).abs() > 3 * std).sum())
    return {"iqr_count": int(((values < low) | (values > high)).sum()),
            "iqr_lower": float(low), "iqr_upper": float(high), "z_count": z_count}


def profile_data(frame: pd.DataFrame, *, normalized=False, exact_duplicates=None) -> dict:
    """Profile without changing source values or recording individual personal data."""
    mapping = {name: name for name in frame} if normalized else column_mapping(frame)
    rows = len(frame)
    columns = []
    for original, name in mapping.items():
        values = frame[original]
        text = values.astype("string")
        stripped = text.str.strip()
        blanks = values.isna() | stripped.eq("").fillna(False)
        column = {
            "column": original, "standardized": name, "dtype": str(values.dtype),
            "private": original.strip().casefold() in PRIVATE,
            "missing": int(blanks.sum()), "missing_pct": float(blanks.mean() * 100) if rows else 0.0,
            "unique": int(text[~blanks].nunique()), "whitespace": int(text.ne(stripped).sum()),
        }
        observed = stripped.mask(blanks)
        if name in DATE_FIELDS:
            dates = values if pd.api.types.is_datetime64_any_dtype(values) else parse_date(observed)
            column["invalid_dates"] = int((~blanks & dates.isna()).sum())
            column["date_patterns"] = {
                pattern: int(count) for pattern, count in
                observed.where(observed.str.fullmatch(r"[0-9/ :\-]+", na=False),
                               "<unrecognized>").mask(blanks)
                .str.replace(r"\d", "d", regex=True).value_counts().items()
            }
        if name in IDS:
            column["invalid_identifiers"] = int((~blanks & ~observed.str.fullmatch(r"[0-9]+", na=False)).sum())
            column["repeated_identifier_rows"] = int(observed.dropna().duplicated(keep=False).sum())
        if name in CATEGORIES:
            canonical = observed.str.casefold().map({v.casefold(): v for v in CATEGORIES[name]})
            column["inconsistent_categories"] = int((observed.notna() & (canonical.isna() | text.ne(canonical))).sum())
            column["categories"] = {str(key): int(count) for key, count in
                                    canonical.fillna("<unrecognized>").mask(blanks).value_counts().items()}
        if name in NUMERIC:
            if name in {"product_status", "late_delivery_risk"}:
                observed = observed.replace({"True": "1", "False": "0"})
            numeric = parse_numbers(observed)
            invalid = (~blanks & numeric.isna()) | domain_invalid(name, numeric)
            valid = numeric[~invalid].dropna()
            column["invalid_numeric"] = int(invalid.sum())
            column["statistics"] = {key: float(value) for key, value in valid.describe().items()
                                    if pd.notna(value)}
            column["outliers"] = outlier_statistics(valid)
        columns.append(column)
    if exact_duplicates is None:
        exact_duplicates = int(frame.duplicated().sum())
    return {"rows": rows, "column_count": len(columns), "exact_duplicates": exact_duplicates,
            "columns": columns}

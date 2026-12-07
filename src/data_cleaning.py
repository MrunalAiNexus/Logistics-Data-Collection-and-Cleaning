"""DataCo field definitions and order-line cleaning."""
import re
from dataclasses import dataclass

import numpy as np
import pandas as pd

from config import SENSITIVE_COLUMNS

DATE_FIELDS = ("order_date", "shipping_date")
ALIASES = {"order date (DateOrders)": "order_date", "shipping date (DateOrders)": "shipping_date"}
IDS = ("order_id", "order_item_id")
STATUSES = ("Advance shipping", "Late delivery", "Shipping canceled", "Shipping on time")
MODES = ("First Class", "Same Day", "Second Class", "Standard Class")
CATEGORIES = {"delivery_status": STATUSES, "shipping_mode": MODES}
NUMERIC = {
    "days_for_shipping_real", "days_for_shipment_scheduled", "benefit_per_order",
    "sales_per_customer", "order_item_discount", "order_item_discount_rate",
    "order_item_product_price", "order_item_profit_ratio", "order_item_quantity",
    "sales", "order_item_total", "order_profit_per_order", "product_price",
    "late_delivery_risk", "product_status",
}
NONNEGATIVE = NUMERIC - {"benefit_per_order", "order_item_profit_ratio", "order_profit_per_order"}
REQUIRED = (*IDS, *DATE_FIELDS, "order_item_quantity", "delivery_status", "shipping_mode")
PRIVATE = SENSITIVE_COLUMNS | {"customer city", "customer state", "customer country",
                               "order city", "order zipcode", "product image"}
ROW = "source_record"
UNKNOWN_FIELDS = ("customer_segment",)


def column_mapping(columns) -> dict[str, str]:
    """Convert source names to unique snake_case labels."""
    mapping = {name: ALIASES.get(name, re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_"))
               for name in columns}
    if "" in mapping.values() or len(set(mapping.values())) != len(mapping) or ROW in mapping.values():
        raise ValueError("Input column names collide after normalization or use a reserved name.")
    return mapping


def parse_date(values: pd.Series) -> pd.Series:
    """Read month-first DataCo timestamps and the canonical export format."""
    native = pd.to_datetime(values, format="%m/%d/%Y %H:%M", errors="coerce")
    canonical = pd.to_datetime(values, format="%Y-%m-%d %H:%M:%S", errors="coerce")
    parsed = native.fillna(canonical)
    return parsed.where(parsed.between(pd.Timestamp.min, pd.Timestamp.max)).astype("datetime64[ns]")


def parse_numbers(values: pd.Series) -> pd.Series:
    """Interpret finite numbers without assuming a currency or thousands separator."""
    numeric = pd.to_numeric(values, errors="coerce")
    return numeric.where(np.isfinite(numeric))


def domain_invalid(name: str, values: pd.Series) -> pd.Series:
    """Identify impossible values while allowing signed profit measures."""
    invalid = pd.Series(False, index=values.index)
    if name in NONNEGATIVE:
        invalid |= values.lt(0).fillna(False)
    if name in {"order_item_quantity", "days_for_shipping_real", "days_for_shipment_scheduled"}:
        invalid |= values.mod(1).ne(0).fillna(False) & values.notna()
        invalid |= values.ge(2**63).fillna(False)
    if name == "order_item_quantity":
        invalid |= values.eq(0).fillna(False)
    if name in {"late_delivery_risk", "product_status"}:
        invalid |= values.notna() & ~values.isin([0, 1])
    if name == "order_item_discount_rate":
        invalid |= values.gt(1).fillna(False)
    return invalid


@dataclass
class CleaningResult:
    data: pd.DataFrame
    rejected: pd.DataFrame
    mapping: dict[str, str]
    operations: dict[str, int]
    key_review: dict[str, int]


def clean_data(raw: pd.DataFrame) -> CleaningResult:
    """Normalize a DataCo frame and assign a single audit entry to each exclusion."""
    mapping = column_mapping(raw.columns)
    missing = set(REQUIRED) - set(mapping.values())
    if missing:
        raise ValueError(f"Missing required DataCo columns: {', '.join(sorted(missing))}")
    duplicates = raw.duplicated()
    reasons: dict[int, list[str]] = {}
    operations = {}

    def record(rule, mask, *, reject=True):
        selected = mask.fillna(False)
        operations[rule] = int(selected.sum())
        if reject:
            for index in selected[selected].index:
                reasons.setdefault(int(index), []).append(rule)

    record("exact_duplicate", duplicates)
    frame = raw[[name for name in raw if name.strip().casefold() not in PRIVATE]].rename(columns=mapping).copy()
    operations["privacy_columns_excluded"] = len(raw.columns) - len(frame.columns)
    trimmed = 0
    for name in frame:
        values = frame[name].astype("string")
        trimmed += int(values.ne(values.str.strip()).sum())
        frame[name] = values.str.strip().replace("", pd.NA)
    operations["whitespace_fields_trimmed"] = trimmed
    for name in IDS:
        record(f"invalid_{name}", ~frame[name].str.fullmatch(r"[0-9]+", na=False))
    candidate = ~duplicates & frame["order_item_id"].notna()
    order_counts = frame.loc[candidate, "order_id"].value_counts()
    item_counts = frame.loc[candidate, "order_item_id"].value_counts()
    key_review = {
        "repeated_order_ids": int(order_counts.gt(1).sum()),
        "rows_in_repeated_orders": int(order_counts[order_counts.gt(1)].sum()),
        "conflicting_order_item_ids": int(item_counts.gt(1).sum()),
    }
    record("conflicting_order_item_id", candidate & frame["order_item_id"].isin(item_counts[item_counts.gt(1)].index))
    for name in DATE_FIELDS:
        frame[name] = parse_date(frame[name])
        record(f"invalid_{name}", frame[name].isna())
    record("shipping_before_order", frame["shipping_date"].lt(frame["order_date"]))
    for name in sorted(NUMERIC.intersection(frame.columns)):
        values = frame[name]
        if name in {"late_delivery_risk", "product_status"}:
            values = values.replace({"True": "1", "False": "0"})
        numbers = parse_numbers(values)
        invalid = (values.notna() & numbers.isna()) | domain_invalid(name, numbers)
        if name == "order_item_quantity":
            record(f"invalid_{name}", invalid | numbers.isna())
        else:
            record(f"invalid_{name}_set_missing", invalid, reject=False)
        numbers = numbers.mask(invalid)
        if name in {"late_delivery_risk", "product_status"}:
            frame[name] = numbers.map({0: False, 1: True}).astype("boolean")
        elif name in {"order_item_quantity", "days_for_shipping_real", "days_for_shipment_scheduled"}:
            frame[name] = numbers.astype("Int64")
        else:
            frame[name] = numbers.astype("Float64")
    for name, allowed in CATEGORIES.items():
        values = frame[name]
        canonical = values.str.casefold().map({value.casefold(): value for value in allowed})
        record(f"unknown_{name}", canonical.isna())
        operations[f"normalized_{name}"] = int(values.ne(canonical).sum())
        frame[name] = canonical.astype(pd.CategoricalDtype(allowed))
    for name in UNKNOWN_FIELDS:
        if name in frame:
            operations[f"unknown_filled_{name}"] = int(frame[name].isna().sum())
            frame[name] = frame[name].fillna("Unknown").astype("category")

    rejected = pd.DataFrame(
        [(index, "|".join(rules)) for index, rules in sorted(reasons.items())],
        columns=[ROW, "rule_ids"],
    )
    cleaned = frame.drop(index=list(reasons))
    cleaned.index.name = ROW
    return CleaningResult(cleaned, rejected, mapping, operations, key_review)

"""Verify cleaning semantics with synthetic order lines."""
import pandas as pd

from src.data_cleaning import clean_data
from src.data_profiling import profile_data


def sample():
    return pd.DataFrame([
        ("001", "010", "1/2/2017 9:00", "1/3/2017 8:00", "2", " late delivery ", " First Class ", "-7.2", "1", "private@example.test", ""),
        ("001", "011", "1/2/2017 9:00", "1/3/2017 8:00", "200", "Late delivery", "First Class", "12", "0", "", ""),
        ("003", "012", "1/2/2017 9:00", "1/1/2017 8:00", "0", "bad", "First Class", "", "5", "", ""),
    ], columns=["Order Id", "Order Item Id", "order date (DateOrders)", "shipping date (DateOrders)",
                "Order Item Quantity", "Delivery Status", "Shipping Mode", "Benefit per order",
                "Late_delivery_risk", "Customer Email", "Customer Segment"],
        index=[2, 3, 4])


def test_cleaning_preserves_grain_and_audits_exclusions():
    """Valid repeated orders survive, and each excluded source record is listed once."""
    raw = sample()
    raw = pd.concat([raw, raw.iloc[[0]].set_axis([5])])
    pristine = raw.copy(deep=True)
    result = clean_data(raw)
    pd.testing.assert_frame_equal(raw, pristine)
    assert result.data["order_id"].tolist() == ["001", "001"]
    assert result.data["order_item_quantity"].tolist() == [2, 200]
    assert result.data.iloc[0]["benefit_per_order"] == -7.2
    assert result.data.iloc[0]["customer_segment"] == "Unknown"
    assert "customer_email" not in result.data
    assert result.rejected["source_record"].tolist() == [4, 5]
    assert "shipping_before_order" in result.rejected.iloc[0]["rule_ids"]
    assert result.rejected.iloc[1]["rule_ids"] == "exact_duplicate"
    assert result.key_review["repeated_order_ids"] == 1


def test_cleaning_is_idempotent():
    """Recleaning normalized in-memory values preserves types and order."""
    first = clean_data(sample()).data
    second = clean_data(first).data
    pd.testing.assert_frame_equal(first, second)


def test_conflicting_business_keys_are_accounted_for():
    """Distinct rows with the same order-item ID are both quarantined."""
    raw = sample()
    raw.loc[3, "Order Item Id"] = "010"
    result = clean_data(raw)
    assert result.key_review["conflicting_order_item_ids"] == 1
    assert result.rejected.iloc[:2]["rule_ids"].tolist() == ["conflicting_order_item_id"] * 2


def test_raw_profile_reports_issues_without_values():
    """The profile counts defects and excludes private individual values."""
    result = profile_data(sample())
    columns = {item["standardized"]: item for item in result["columns"]}
    assert result["rows"] == 3
    assert columns["delivery_status"]["inconsistent_categories"] == 2
    assert columns["customer_email"]["private"]
    assert "private@example.test" not in str(result)
    assert columns["order_item_quantity"]["invalid_numeric"] == 1


def test_iqr_flags_extremes_without_inventing_z_scores():
    """An extreme measurement is an IQR flag even when z-score is inapplicable."""
    from src.data_profiling import outlier_statistics
    result = outlier_statistics(pd.Series([1, 1, 1, 2, 20]))
    assert result["iqr_count"] == 1
    assert result["z_count"] is None

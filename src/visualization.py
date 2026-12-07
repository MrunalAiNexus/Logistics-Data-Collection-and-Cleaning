"""Generate publication-ready charts from verified pipeline artifacts."""
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd
import seaborn as sns

from src.data_cleaning import parse_date
from src.artifacts import staged_output

BLUE = "#86b6e2"
DARK = "#315d87"


def generate_charts(raw_profile: dict, clean_profile: dict, comparison: list[dict],
                    validation: list[dict], cleaned: pd.DataFrame, directory: Path) -> list[dict]:
    """Write 300-DPI PNGs and return their captions and interpretation."""
    directory.mkdir(parents=True, exist_ok=True)
    sns.set_theme(style="whitegrid", palette=[BLUE, DARK])
    figures = []

    def save(name, title, xlabel, ylabel, interpretation, draw):
        figure, axis = plt.subplots(figsize=(8, 4.4), layout="constrained")
        try:
            draw(axis)
            axis.set(title=title, xlabel=xlabel, ylabel=ylabel)
            with staged_output(directory / name) as staged:
                figure.savefig(staged, dpi=300, facecolor="white")
        finally:
            plt.close(figure)
        figures.append({"file": name, "title": title, "interpretation": interpretation})

    def bars(axis, labels, values):
        rectangles = axis.bar(labels, values, color=[BLUE, DARK][:len(values)] if len(values) <= 2 else BLUE)
        axis.bar_label(rectangles, fmt="%.3g", padding=3, fontsize=8)
        axis.margins(y=0.18)

    for label, profile in (("before", raw_profile), ("after", clean_profile)):
        top = sorted((field for field in profile["columns"] if not field["private"]),
                     key=lambda field: field["missing_pct"], reverse=True)[:8]
        def draw_missing(axis):
            rectangles = axis.barh([field["standardized"] for field in top],
                                   [field["missing_pct"] for field in top], color=BLUE)
            axis.invert_yaxis()
            axis.bar_label(rectangles, fmt="%.2f", padding=3, fontsize=8)
            axis.set_xlim(0, 112)
        save(f"missing_{label}.png", f"Missing values {label} cleaning", "Missing values (%)", "Field",
             f"The eight eligible columns with the highest missing-value rates {label} cleaning.", draw_missing)

    metrics = {item["metric"]: item for item in comparison}
    for name, metric, title, units in [
        ("duplicates", "Exact duplicates", "Exact duplicate records", "Records"),
        ("completeness", "Completeness (%)", "Dataset completeness", "Filled cells (%)"),
    ]:
        item = metrics[metric]
        save(f"{name}.png", title, "Processing stage", units,
             f"Before: {item['before']}. After: {item['after']}.",
             lambda axis: bars(axis, ["Before", "After"], [item["before"], item["after"]]))

    duration = (parse_date(cleaned["shipping_date"]) - parse_date(cleaned["order_date"])).dt.total_seconds() / 86400
    save("dispatch_duration.png", "Order-to-dispatch duration", "Days from order to dispatch", "Order lines",
         f"The median observed dispatch duration is {duration.median():.2f} days.",
         lambda axis: sns.histplot(duration, bins=24, ax=axis, color=BLUE))
    counts = cleaned["delivery_status"].value_counts()
    save("shipment_status.png", "Recorded delivery status", "Status", "Order lines",
         f"The most frequent recorded status is {counts.index[0]} ({counts.iloc[0]:,} lines).",
         lambda axis: bars(axis, counts.index.tolist(), counts.tolist()))
    shipping_cols = ["days_for_shipping_real", "days_for_shipment_scheduled"]
    if all(name in cleaned and pd.to_numeric(cleaned[name], errors="coerce").notna().any()
           for name in shipping_cols):
        def shipping_days(axis):
            for name, label, color in zip(shipping_cols, ("Reported real", "Scheduled"), (BLUE, DARK)):
                values = pd.to_numeric(cleaned[name], errors="coerce").dropna()
                axis.hist(values, bins=20, alpha=0.55,
                          label=label, color=color)
            axis.legend()
        save("shipping_days.png", "Reported and scheduled shipping days", "Days", "Order lines",
             "The distributions compare the two source fields without assuming a receipt timestamp.",
             shipping_days)
    quantities = pd.to_numeric(cleaned["order_item_quantity"], errors="coerce").dropna()
    save("outliers.png", "Order item quantity and IQR outliers", "Units per order line", "Measurement",
         "Points beyond the whiskers are statistical flags. Valid extreme quantities remain in the cleaned data.",
         lambda axis: axis.boxplot(quantities, tick_labels=["Quantity"], patch_artist=True,
                                   boxprops={"facecolor": BLUE}))

    def validation_plot(axis):
        severities = ["Critical", "Warning", "Informational"]
        statuses = ["passed", "failed", "not_applicable"]
        tally = pd.crosstab(pd.DataFrame(validation)["severity"], pd.DataFrame(validation)["status"])
        tally.reindex(index=severities, columns=statuses, fill_value=0).plot.bar(
            ax=axis, color=[BLUE, DARK, "#d7e8f6"], rot=0)
        axis.legend(title="Rule status")

    save("validation.png", "Validation outcomes by severity", "Severity", "Rules",
         "Counts are rules by outcome. An informational failure can indicate missing values.",
         validation_plot)

    def quality_plot(axis):
        keys = ["Completeness (%)", "Uniqueness (%)", "Validation pass rate (%)"]
        table = pd.DataFrame({label: [metrics[key][field] for key in keys]
                              for label, field in (("Before", "before"), ("After", "after"))},
                             index=["Completeness", "Uniqueness", "Rule checks"])
        table.plot.bar(ax=axis, color=[BLUE, DARK], rot=0)
        axis.legend(title="Processing stage")
        axis.set_ylim(0, 110)
    save("quality_comparison.png", "Before-and-after quality rates", "Metric", "Percent",
         "Rates use the comparable schema and shared business rules. See the metrics table for denominators.",
         quality_plot)
    return figures


def workflow_chart(path: Path) -> None:
    """Render the sequence of processing stages for the Word report."""
    figure, axis = plt.subplots(figsize=(8, 3.4), layout="constrained")
    try:
        axis.set_xlim(0, 1)
        axis.set_ylim(0, 1)
        axis.axis("off")
        labels = ["Acquire and verify", "Ingest and profile", "Assess raw quality",
                  "Clean and validate", "Export and compare", "Chart and report"]
        points = [(0.17, 0.7), (0.5, 0.7), (0.83, 0.7), (0.83, 0.3), (0.5, 0.3), (0.17, 0.3)]
        for index, (point, label) in enumerate(zip(points, labels)):
            axis.text(*point, label, ha="center", va="center", fontsize=11,
                      bbox={"boxstyle": "round,pad=0.55", "fc": "#e6f1fb", "ec": DARK})
            if index:
                axis.annotate("", xy=point, xytext=points[index - 1],
                              arrowprops={"arrowstyle": "->", "color": DARK,
                                          "shrinkA": 58 if index != 3 else 19,
                                          "shrinkB": 58 if index != 3 else 19})
        with staged_output(path) as staged:
            figure.savefig(staged, dpi=300, facecolor="white")
    finally:
        plt.close(figure)

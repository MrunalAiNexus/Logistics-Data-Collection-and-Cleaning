"""Paths and settings for logistics data ingestion."""

from pathlib import Path

ROOT = Path(__file__).resolve().parent
RAW_DIR = ROOT / "data" / "raw"
DATACO_SOURCE = RAW_DIR / "DataCoSupplyChainDataset.csv"
DATACO_SHA256 = "fa6d022ed437155e1a2f0378710602848703c8a7f203f7ff5d77805bf8480aa6"
DATACO_URL = (
    "https://data.mendeley.com/public-files/datasets/8gx2fvg2k6/files/"
    "72784be5-36d3-44fe-b75d-0edbf1999f65/file_downloaded"
)
CSV_ENCODINGS = ("utf-8-sig", "cp1252")
DATACO_ENCODING = "cp1252"
DOWNLOAD_TIMEOUT = (10, 30)
BLOCK_SIZE = 1024 * 1024
PREVIEW_ROWS = 10
AUDIT_LOG = ROOT / "outputs" / "logs" / "ingestion.jsonl"

SENSITIVE_COLUMNS = frozenset(
    {
        "customer email", "customer fname", "customer lname", "customer password",
        "customer street", "customer id", "order customer id", "customer zipcode",
        "latitude", "longitude",
    }
)
DATACO_MEASUREMENTS = frozenset(
    {
        "days for shipping (real)", "days for shipment (scheduled)",
        "benefit per order", "sales per customer", "order item discount",
        "order item discount rate", "order item product price",
        "order item profit ratio", "order item quantity", "sales",
        "order item total", "order profit per order", "product price",
    }
)

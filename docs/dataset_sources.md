# Dataset research and selection

| Candidate | Source, format, and license | Assignment fit |
| --- | --- | --- |
| DataCo SMART Supply Chain for Big Data Analysis, v5 | Fabian Constante, Fernando Silva, and António Pereira, Mendeley Data, 2019. Structured CSV and companion CSV dictionary. CC BY 4.0. [Publisher record](https://data.mendeley.com/datasets/8gx2fvg2k6/5) | One file covers order items, order and dispatch timing, shipping mode, status, and quantity. |
| Brazilian E-Commerce Public Dataset by Olist | Olist on Kaggle. Linked tables covering around 100,000 orders. CC BY-NC-SA 4.0. [Publisher metadata](https://www.kaggle.com/api/v1/datasets/view/olistbr/brazilian-ecommerce) | Delivery timestamps and freight figures support richer analyses across joined tables. |
| Online Retail II | Daqing Chen, UCI Machine Learning Repository. 43.5 MB Excel workbook, 1,067,371 records, eight documented variables. CC BY 4.0. [Publisher record](https://archive.ics.uci.edu/dataset/502/online%2Bretail%2Bii) | Suitable for invoice and quantity quality checks. The documented schema lacks shipment status and delivery timestamps. |

## Selected source

Use the structured DataCo CSV and its published dictionary. Keep repeated order IDs when they represent separate items. A published analysis reports 180,519 order-item records and 53 original attributes. Actual customer receipt timestamps are absent, so order and shipment dates support dispatch chronology checks. [Published analysis](https://www.emerald.com/mscra/article/8/3/419/1394831/Interpretable-and-leakage-aware-prediction-of)

Exclude customer personal and credential-like fields from previews, logs, and shared artifacts. Preserve the original files locally. Real-world accuracy and timeliness require independent evidence.

## Download and verify

1. Open the [Mendeley version 5 record](https://data.mendeley.com/datasets/8gx2fvg2k6/5).
2. Download `DataCoSupplyChainDataset.csv` and `DescriptionDataCoSupplyChain.csv` from the file list. If individual downloads are unavailable, choose **Download All** and extract those two files. The clickstream is outside the selected dataset.
3. Place both files in `data/raw/` under their original names. Preserve their original bytes, including encoding and line endings.
4. Record SHA-256 digests before and after read-only inspection. On Windows use `Get-FileHash -Algorithm SHA256 -LiteralPath .\data\raw\DataCoSupplyChainDataset.csv, .\data\raw\DescriptionDataCoSupplyChain.csv`. On macOS or Linux use `shasum -a 256 data/raw/DataCoSupplyChainDataset.csv data/raw/DescriptionDataCoSupplyChain.csv`.

## Phase 1 acquisition results

The Mendeley file-list API and both publisher file endpoints returned HTTP 403 in this workspace. Both files were acquired from a public release mirror and matched the independently reported SHA-256 digests of the Mendeley downloads. The digests remained unchanged after inspection. [Publisher digest reference](https://github.com/anishkaranth/da-learn-10-supply-chain#complete-dataset)

| File | Size in bytes | Records excluding header | Header fields | SHA-256 |
| --- | ---: | ---: | ---: | --- |
| [DataCoSupplyChainDataset.csv](https://github.com/trquanganhng/DataCoSupplyChain/releases/download/Download/DataCoSupplyChainDataset.csv) | 95,910,149 | 180,519 | 53 | `fa6d022ed437155e1a2f0378710602848703c8a7f203f7ff5d77805bf8480aa6` |
| [DescriptionDataCoSupplyChain.csv](https://github.com/trquanganhng/DataCoSupplyChain/releases/download/Download/DescriptionDataCoSupplyChain.csv) | 3,444 | 52 | 2 | `9828e34669bd6d77e3b4463364cc44a5d52446b5e246fc258758cfe592566c4b` |

Read-only parsing with Python's CSV reader and Windows-1252 decoding found zero row-width mismatches in either file. The dictionary has fewer entries than the primary CSV has columns. Reconcile their field names during schema inspection.

Attribution for reuse is Constante, F., Silva, F., and Pereira, A. (2019). *DataCo SMART Supply Chain for Big Data Analysis*, version 5. Mendeley Data. [DOI 10.17632/8gx2fvg2k6.5](https://doi.org/10.17632/8gx2fvg2k6.5)

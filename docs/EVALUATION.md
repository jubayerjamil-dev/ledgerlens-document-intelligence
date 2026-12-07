# Evaluation

Measured on Windows with Python 3.12.10 using the local extraction configuration.
Inputs were generated from labeled synthetic invoices. Each timing starts at worker launch and includes subprocess startup, parsing and OCR where needed. It excludes upload, queue wait, vector indexing and UI rendering. Cloud model accuracy and real customer documents require a separate evaluation.

- Field and line-item value accuracy **139/144 (96.5%)**.
- Parse success **8/9 (88.9%)** across all fixtures and **8/8 (100.0%)** across intact fixtures.
- Job failure **1/9 (11.1%)**, with **1** expected corrupt-file rejection.
- Mean worker time **3.495 s** and median **1.472 s**.

| Fixture | Outcome | Invoice records | Correct values | Worker seconds |
| --- | --- | ---: | ---: | ---: |
| Freight-operations.pdf | ready | 2 | 24/24 | 0.710 |
| March-invoice-register.csv | review | 2 | 24/24 | 0.395 |
| Accounts-Q1.xlsx | ready | 2 | 24/24 | 1.472 |
| Legacy-ledger.xls | ready | 1 | 12/12 | 0.631 |
| Invoice-scan-107.png | ready | 1 | 11/12 | 5.200 |
| Invoice-scan-108.jpg | review | 1 | 9/12 | 4.701 |
| Invoice-scan-109.tiff | ready | 1 | 11/12 | 4.552 |
| Scanned-receivable.pdf | ready | 2 | 24/24 | 12.805 |
| Unreadable.pdf | failed | 0 | 0/0 | 0.988 |

Correct values are scored against explicit ground truth. Invoice fields are matched by invoice number, then line items by position. Amounts are compared as decimals and text is case-insensitive. Validation flags indicate review and still count as parsed documents.

| Field | Correct | Expected |
| --- | ---: | ---: |
| number | 12 | 12 |
| date | 11 | 12 |
| supplier | 12 | 12 |
| customer | 9 | 12 |
| subtotal | 12 | 12 |
| tax | 12 | 12 |
| total | 12 | 12 |
| currency | 12 | 12 |
| line items | 47 | 48 |

## Large digital PDF

A synthetic 1,000-page PDF (513,917 bytes) with one invoice and 999 text appendix pages reached **ready** in **2.587 s** with **12/12** correct invoice values. A 1,000-page scan would require substantially more OCR work. It was outside this benchmark.

Reproduce with `python -m scripts.evaluate`.

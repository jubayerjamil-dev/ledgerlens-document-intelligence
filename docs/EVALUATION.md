# Evaluation

Measured on Windows (8 logical CPUs) with Python 3.12.10 using the local extraction configuration (no cloud model).
Inputs were generated from labeled synthetic invoices. Each timing starts at worker launch and includes subprocess startup, parsing and OCR where needed. It excludes upload, queue wait, vector indexing and UI rendering. Cloud model accuracy and real customer documents require a separate evaluation.

- Field and line-item value accuracy **180/184 (97.8%)**.
- Parse success **11/12 (91.7%)** across all fixtures and **11/11 (100.0%)** across intact fixtures.
- Job failure **1/12 (8.3%)**, with **1** expected corrupt-file rejection.
- Mean worker time **3.542 s** and median **0.896 s**.
- **2** parsed documents were routed to manual review because a value was missing, unverifiable or inconsistent.

| Fixture | Outcome | Invoice records | Correct values | Worker seconds |
| --- | --- | ---: | ---: | ---: |
| Freight-operations.pdf | ready | 2 | 24/24 | 0.520 |
| March-invoice-register.csv | review | 2 | 24/24 | 0.511 |
| Accounts-Q1.xlsx | ready | 2 | 24/24 | 1.031 |
| Legacy-ledger.xls | ready | 1 | 12/12 | 0.520 |
| Invoice-scan-107.png | ready | 1 | 12/12 | 7.582 |
| Invoice-scan-108.jpg | ready | 1 | 12/12 | 6.306 |
| Invoice-scan-109.tiff | ready | 1 | 12/12 | 6.048 |
| Scanned-receivable.pdf | ready | 2 | 24/24 | 12.123 |
| Varied-layout.pdf | ready | 1 | 12/12 | 0.531 |
| Degraded-scan-121.jpg | review | 1 | 8/12 | 6.046 |
| Multi-row-register.csv | ready | 1 | 16/16 | 0.528 |
| Unreadable.pdf | failed | 0 | 0/0 | 0.762 |

Correct values are scored against explicit ground truth. Invoice fields are matched by invoice number, then line items by position. Amounts are compared as decimals and text is case-insensitive. Validation flags indicate review and still count as parsed documents.

| Field | Correct | Expected |
| --- | ---: | ---: |
| number | 15 | 15 |
| date | 15 | 15 |
| supplier | 15 | 15 |
| customer | 15 | 15 |
| subtotal | 15 | 15 |
| tax | 15 | 15 |
| total | 15 | 15 |
| currency | 15 | 15 |
| line items | 60 | 64 |

## Large digital PDF

A synthetic 1,000-page PDF (513,917 bytes) with one invoice and 999 text appendix pages reached **ready** in **1.044 s** with **12/12** correct invoice values.

## Scanned PDF throughput

A synthetic 10-page image-only PDF (one invoice per page) reached **ready** in **45.3 s** (**4.53 s per page**, 1 OCR process) with **120/120** correct values. At that rate a 1,000-page scan would take roughly **75 minutes**. This is an extrapolation, not a measurement. Long scans stay alive while pages advance: the worker stops a parser only when it makes no page progress for `LEDGER_JOB_TIMEOUT` seconds, and reviewers see page progress in the dashboard. On servers with more cores, `LEDGER_OCR_WORKERS` enables parallel OCR processes; on the 4-core test laptop it did not improve throughput, so it is off by default.

Reproduce with `python -m scripts.evaluate`. Export `LEDGER_GEMINI_KEY` and `LEDGER_GEMINI_MODEL` first to measure Gemini-assisted extraction.

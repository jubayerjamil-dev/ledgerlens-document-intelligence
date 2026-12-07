# Evaluation

Measured on Windows (8 logical CPUs) with Python 3.12.10 using Gemini-assisted extraction (`gemini-3.5-flash-lite`) for incomplete local results.
Inputs were generated from labeled synthetic invoices. Each timing starts at worker launch and includes subprocess startup, parsing and OCR where needed. It excludes upload, queue wait, vector indexing and UI rendering. The figures describe this synthetic dataset.

- Field and line-item value accuracy **194/196 (99.0%)**.
- Parse success **12/13 (92.3%)** across all fixtures and **12/12 (100.0%)** across intact fixtures.
- Job failure **1/13 (7.7%)**, with **1** expected corrupt-file rejection.
- Mean worker time **6.491 s** and median **1.790 s**.
- **2** parsed documents were routed to manual review because a value was missing, unverifiable or inconsistent.

- Records that used a live Gemini response **1**. Documents reporting a Gemini fallback **1**.
- This run adds an invoice with a buyer label outside the local parser's rules to exercise Gemini. Its aggregate includes that extra fixture.

| Fixture | Outcome | Invoice records | Correct values | Worker seconds |
| --- | --- | ---: | ---: | ---: |
| Freight-operations.pdf | ready | 2 | 24/24 | 1.042 |
| March-invoice-register.csv | review | 2 | 24/24 | 0.776 |
| Accounts-Q1.xlsx | ready | 2 | 24/24 | 1.527 |
| Legacy-ledger.xls | ready | 1 | 12/12 | 0.773 |
| Invoice-scan-107.png | ready | 1 | 12/12 | 9.592 |
| Invoice-scan-108.jpg | ready | 1 | 12/12 | 10.175 |
| Invoice-scan-109.tiff | ready | 1 | 12/12 | 14.400 |
| Scanned-receivable.pdf | ready | 2 | 24/24 | 27.945 |
| Varied-layout.pdf | ready | 1 | 12/12 | 2.169 |
| Degraded-scan-121.jpg | ready | 1 | 11/12 | 12.396 |
| Multi-row-register.csv | ready | 1 | 16/16 | 0.775 |
| Unreadable.pdf | failed | 0 | 0/0 | 1.022 |
| Gemini-assisted.pdf | review | 1 | 11/12 | 1.790 |

Correct values are scored against explicit ground truth. Invoice fields are matched by invoice number, then line items by position. Amounts are compared as decimals and text is case-insensitive. Validation flags indicate review and still count as parsed documents.

| Field | Correct | Expected |
| --- | ---: | ---: |
| number | 16 | 16 |
| date | 16 | 16 |
| supplier | 16 | 16 |
| customer | 15 | 16 |
| subtotal | 16 | 16 |
| tax | 16 | 16 |
| total | 16 | 16 |
| currency | 16 | 16 |
| line items | 67 | 68 |

## Large digital PDF

A synthetic 1,000-page PDF (513,917 bytes) with one invoice and 999 text appendix pages reached **ready** in **2.397 s** with **12/12** correct invoice values.

## Scanned PDF throughput

A synthetic 10-page image-only PDF (one invoice per page) reached **ready** in **79.0 s** (**7.90 s per page**, 1 OCR process) with **120/120** correct values. At that rate a 1,000-page scan would take roughly **132 minutes**. This is an extrapolation, not a measurement. Long scans stay alive while pages advance: the worker stops a parser only when it makes no page progress for `LEDGER_JOB_TIMEOUT` seconds, and reviewers see page progress in the dashboard. On servers with more cores, `LEDGER_OCR_WORKERS` enables parallel OCR processes; on the 4-core test laptop it did not improve throughput, so it is off by default.

Reproduce the local benchmark with `python -m scripts.evaluate`. To measure Gemini-assisted extraction separately, configure `.env` and run `python -m scripts.evaluate --gemini --output docs/EVALUATION-GEMINI.md`.

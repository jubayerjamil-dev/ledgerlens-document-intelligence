# LedgerLens

LedgerLens is a local-first invoice review workspace. It ingests documents in the background, flags questionable values, and lets reviewers search, correct, compare, and reprocess records.

## Run on Windows

Use Python 3.12 (64-bit) and Node.js 24. Run these commands from this folder in PowerShell.

```powershell
py -3.12 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
Push-Location frontend
npm.cmd ci
npm.cmd run build
Pop-Location
.venv\Scripts\python.exe -m app
```

Open [the local dashboard](http://127.0.0.1:8000). On subsequent Windows runs, double-click `Start-LedgerLens.cmd` or use `--port 8010` on the command line to choose another port. On Linux use `python3.12 -m venv .venv` and `.venv/bin/python`. The server serves the built React app and the API from one origin.

For a synthetic demo, install `requirements-dev.txt`, run `python -m scripts.fixtures workspace/samples` using the virtual environment, then upload files from that folder. The freight PDF and March register share an invoice number and supplier. Their disagreement demonstrates the comparison workflow.

## Assessment coverage

| Task | Where it is implemented |
| --- | --- |
| 1. Document processing | [app/pipeline.py](app/pipeline.py): PDFium text for digital PDFs, RapidOCR for scanned pages and PNG/JPG/TIFF (multi-frame), openpyxl/xlrd per sheet, CSV with delimiter detection. Signature checks, size and page limits; corrupt files fail with a readable message. |
| 2. AI extraction | [app/invoices.py](app/invoices.py) local extractor plus optional Gemini structured output in [app/pipeline.py](app/pipeline.py). Every model value must be stated in the source text. Missing or ambiguous values stay `null`. |
| 3. Validation | `validate()` in [app/invoices.py](app/invoices.py): missing or invalid fields, negative amounts, subtotal + tax vs total, line items vs subtotal, quantity × price vs amount. Duplicate files and invoices are detected in [app/store.py](app/store.py). Flagged records get the **Needs review** status. |
| PDF–PDF and PDF–Excel cross verification | Records with the same invoice number and supplier are compared field by field and by line-item count and sum ([app/store.py](app/store.py)). |
| 4. REST API | [app/server.py](app/server.py): upload, status, results, JSON export, search, corrections, retry. A background worker ([app/worker.py](app/worker.py)) handles parsing and OCR. |
| 5. Database and search | SQLite schema ([app/schema.sql](app/schema.sql)) holds metadata, text, results, validation and history. FTS5 provides keyword search; related-concept search uses vocabulary plus optional BGE vectors. |
| 6. Frontend | React ([frontend/src](frontend/src)): multi-file upload, live status with page progress, review drawer with flagged fields, corrections, comparisons, history, search and filters. |
| 7. Testing and evaluation | [tests/test_app.py](tests/test_app.py), [frontend/e2e](frontend/e2e), [test results](docs/TEST-RESULTS.md) and [measured evaluation](docs/EVALUATION.md). |

Technology choices that differ from the suggested stack (SQLite rather than PostgreSQL, a durable SQLite queue rather than Redis/BullMQ, vectors in SQLite rather than a vector database) are explained in [architecture](docs/ARCHITECTURE.md#design-decisions).

## Processing and search

- Digital PDFs use PDFium text extraction. Scanned pages, PNG, JPEG and TIFF use local RapidOCR. Small images are upscaled before OCR so word spacing survives. XLSX and XLS are read sheet by sheet. CSV supports UTF-8 and BOM-marked UTF-16 with comma, semicolon or tab delimiters.
- The local extractor handles explicitly labeled fields in common variants, including `Invoice No.`, `Bill To:` with the name on the next line, `VAT (10%)` and `Total Amount Due`. It also reads pipe-separated item rows and spreadsheet registers, where continuation rows join the invoice above and `Total` rows are skipped. Unreadable or ambiguous values remain empty, for example `04/05/2026` or a document that names two currencies. Checks use exact decimal arithmetic. An invoice number plus supplier identifies duplicate records and cross-document candidates.
- Long documents report page progress to the dashboard. `LEDGER_JOB_TIMEOUT` (default 900 s) stops a parser only when it makes no progress for that long, so a 1,000-page scan can finish (the absolute cap is 4 hours). `LEDGER_OCR_WORKERS` enables parallel OCR processes on machines with spare cores.
- Keyword search uses SQLite FTS5. Related-concept search adds an invoice-domain vocabulary and optional BGE vector similarity. Set up local embeddings with `python -m scripts.prepare_model` before uploading the documents you want vector-indexed. Runtime searches use the local cache.
- For optional Gemini structured extraction, copy `.env.example` to `.env` and set the model ID and key locally. This can send extracted invoice text to Google. Local parsing, validation, and evidence checks still run. See [AI disclosure](docs/AI-DISCLOSURE.md) for details.
- To measure Gemini separately using synthetic fixtures, run `python -m scripts.evaluate --gemini --output docs/EVALUATION-GEMINI.md`. The command requires a live response before it writes a report.
- Upload limits are 12 files per batch, 25 MiB per file and 65 MiB per request. The worker supports PDFs with up to 1,200 pages and caps image dimensions and extracted text.

## Security and deployment

Uploads use a format allowlist, signature checks, application-generated storage IDs and private storage outside the static directory. The app applies request and ZIP expansion limits, same-origin mutation checks, parameterized SQL and strict browser response headers. A separate subprocess handles document parsing and is stopped when it makes no progress within the configured limit. A subprocess shares the service account's privileges. For real financial documents, use a managed deployment with a restricted account, encrypted storage, backups, and network controls. See [deployment](docs/DEPLOYMENT.md).

This is a single-workspace application. SQLite and one job worker are appropriate for the assessment and a small review team. A multi-tenant rollout would require authentication and authorization per tenant, audit retention, a separate restricted job service, and measured performance at target workload. The included benchmarks cover a synthetic 1,000-page text PDF and a 10-page scanned PDF for OCR throughput.

## Verification

```powershell
.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.venv\Scripts\python.exe -m unittest discover -s tests -v
.venv\Scripts\python.exe -m scripts.evaluate
Push-Location frontend
npm.cmd test
Pop-Location
```

The browser suite uses local Chrome on Windows when installed. Set `PLAYWRIGHT_CHROME` to use a different Chromium executable, or install Chromium with `npx playwright install chromium`. It starts an isolated workspace on port 8019. The evaluation reports synthetic extraction accuracy, elapsed worker time, success rate and failure rate.

- [Architecture and API](docs/ARCHITECTURE.md)
- [Local evaluation](docs/EVALUATION.md) and [live Gemini-assisted evaluation](docs/EVALUATION-GEMINI.md)
- [Test results](docs/TEST-RESULTS.md)
- [Walkthrough and captions](docs/WALKTHROUGH.md)
- [AI prompts and AI-assisted development disclosure](docs/AI-DISCLOSURE.md)
- [Private cloud deployment](docs/DEPLOYMENT.md)
- [Claude handoff](CLAUDE.md)

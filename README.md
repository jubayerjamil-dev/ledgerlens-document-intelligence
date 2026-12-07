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

## Processing and search

- Digital PDFs use PDFium text extraction. Scanned pages, PNG, JPEG and TIFF use local RapidOCR. XLSX and XLS are read sheet by sheet. CSV supports UTF-8 and BOM-marked UTF-16.
- The local extractor handles explicitly labeled fields and supported table layouts. Unreadable or ambiguous values remain empty. It uses exact decimal arithmetic for checks and an invoice number plus supplier to identify duplicate records and cross-document candidates.
- Keyword search uses SQLite FTS5. Related-concept search adds an invoice-domain vocabulary and optional BGE vector similarity. Set up local embeddings with `python -m scripts.prepare_model` before uploading the documents you want vector-indexed. Runtime searches use the local cache.
- For optional Gemini structured extraction, copy `.env.example` to `.env` and set the model ID and key locally. This can send extracted invoice text to Google. Local parsing, validation, and evidence checks still run. See [AI disclosure](docs/AI-DISCLOSURE.md) for details.
- Upload limits are 12 files per batch, 25 MiB per file and 65 MiB per request. The worker supports PDFs with up to 1,200 pages, caps image dimensions and extracted text, and has a configurable per-job timeout.

## Security and deployment

Uploads use a format allowlist, signature checks, application-generated storage IDs and private storage outside the static directory. The app applies request and ZIP expansion limits, same-origin mutation checks, parameterized SQL and strict browser response headers. A separate subprocess handles document parsing with a wall-clock timeout. A subprocess shares the service account's privileges. For real financial documents, use a managed deployment with a restricted account, encrypted storage, backups, and network controls. See [deployment](docs/DEPLOYMENT.md).

This is a single-workspace application. SQLite and one job worker are appropriate for the assessment and a small review team. A multi-tenant rollout would require authentication and authorization per tenant, audit retention, a separate restricted job service, and measured performance at target workload. The included benchmark covers a 1,000-page text PDF using a synthetic document.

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
- [Measured evaluation](docs/EVALUATION.md)
- [Test results](docs/TEST-RESULTS.md)
- [Walkthrough and captions](docs/WALKTHROUGH.md)
- [Claude handoff](CLAUDE.md)

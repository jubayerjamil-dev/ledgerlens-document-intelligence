# Architecture and API

```mermaid
flowchart LR
    A["React workspace"] -->|Same-origin REST| B["Flask + Waitress"]
    B -->|Save accepted file| C["Private uploads"]
    B <-->|Queue, filters, revisions| D["SQLite"]
    D -->|Claim queued job| E["Background worker"]
    C -->|Read by generated ID| F["Parser subprocess"]
    E -->|Run with time limit| F
    F --> G["PDFium, RapidOCR, openpyxl, xlrd, CSV"]
    F -. Optional structured extraction .-> H["Gemini"]
    F -->|Text and normalized invoice JSON| E
    E -->|Validation, FTS indexes, vectors, history| D
```

The worker uses a database transaction to claim one job, runs its parser in a separate process and commits the result atomically with validation and search data. The parser writes page progress to a private file. The worker copies it to the `documents` row and stops the parser only when it makes no progress for `LEDGER_JOB_TIMEOUT` seconds, with a 4-hour absolute cap. A process lock prevents two instances from running the recovery step on the same workspace. Jobs interrupted mid-processing return to the queue on restart. React refreshes the list and open details periodically. Corrections carry the last observed record version and receive HTTP 409 if another reviewer has edited it.

## Design decisions

| Suggested | Chosen | Reason | Upgrade path |
| --- | --- | --- | --- |
| PostgreSQL or MongoDB | SQLite in WAL mode | One file, no server to install for reviewers, transactional, FTS5 and JSON functions built in. All SQL uses bound parameters. | Port `schema.sql` to PostgreSQL (`tsvector` for FTS, `jsonb` for invoices). `Store` is the only module that issues SQL. |
| Redis + BullMQ | Durable SQLite job table and one worker thread | Jobs survive restarts without another service. Claiming is a `BEGIN IMMEDIATE` transaction, so there are no double claims. | Replace `Store.claim` and `Worker` with a Redis-backed queue and run several worker processes. The parser subprocess contract (path in, JSON out) stays the same. |
| Vector database | BGE-small vectors in SQLite plus a domain vocabulary | The vector count per workspace is small enough for exact dot products. Runtime never downloads models. | Move `embeddings` to pgvector or Qdrant when document volume makes exact search slow. |
| LLM API | Local rules first, optional Gemini structured output | Values must be evidence-backed. The model fills only empty fields, and only with values stated in the text. Without a key, the system remains fully functional offline. | Add a provider with the same `ai_extract` contract. |
| Node.js/NestJS | Flask + Waitress | The pipeline and OCR are Python. One language and one process keep the deployment small. | The REST contract below is framework-independent. |

Parsing runs in a child process per job so that a malicious or pathological file cannot crash the server. The same isolation lets the worker kill it on a stall. Throughput is bounded by OCR at about 4.5 s per scanned page on the 4-core test laptop (see [evaluation](EVALUATION.md)). Digital PDFs process 1,000 pages in about a second.

## Database schema

| Object | Role |
| --- | --- |
| `documents` | File metadata and digest, upload time, current job status, errors, extracted text, processing duration, page progress |
| `invoices` | One or more records per document with source location, normalized JSON, validation issues, indexed normalized identity, and edit version |
| `events` | Ordered per-document history of ingestion, processing, recovery, corrections, and retries |
| `document_search` | SQLite FTS5 index of file names, raw text, structured fields, and domain concepts |
| `embeddings` | Optional local BGE document vectors for approximate semantic ranking by normalized dot product |

An invoice comparison joins equal normalized invoice numbers and supplier names. It shows divergences in dates, customer, subtotal, tax, total, currency, or line-item count and decimal sum. Missing fields surface as incomplete comparisons. This workflow handles PDF–PDF and PDF–spreadsheet matching and leaves uncertain identity matches for manual review.

## HTTP endpoints

| Method and path | Function |
| --- | --- |
| `GET /api/health` | Database connection and active extraction mode |
| `GET /api/documents` | Search and filter with `q`, `mode=keyword\|semantic`, `status` (a status or `active` for queued + processing), and `offset`. Rows include page progress, flag count and the first invoice's number, supplier and total. |
| `POST /api/documents` | Multipart upload using repeated `files` fields. Response lists accepted and rejected files. |
| `GET /api/documents/{id}` | Job status and page progress, extracted text excerpt, invoice data, validation, matching records, history |
| `GET /api/documents/{id}/export` | Structured invoice JSON with validation and cross-document matches, as a download |
| `PATCH /api/documents/{id}/invoices/{invoice_id}` | Full corrected `invoice` and observed `version` |
| `POST /api/documents/{id}/retry` | Requeue a failed job |

Mutating requests require `X-LedgerLens: 1`. Browser origins, when present, must match the app origin. Upload and retry return 202 when accepted. Resource and validation failures return JSON errors. The server uses an unguessable ID for each file and never serves raw uploads.

## Primary documentation

- [Flask uploads and request size limits](https://flask.palletsprojects.com/en/stable/patterns/fileuploads/)
- [PDFium Python page, bitmap, and text APIs](https://pypdfium2.readthedocs.io/en/stable/python_api.html)
- [Pillow image decoding limits](https://pillow.readthedocs.io/en/stable/reference/Image.html)
- [openpyxl streaming reads](https://openpyxl.readthedocs.io/en/stable/optimized.html)
- [xlrd workbook and worksheet classes](https://xlrd.readthedocs.io/en/latest/api.html)
- [React state and lifecycle APIs](https://react.dev/learn)
- [SQLite FTS5](https://www.sqlite.org/fts5.html)
- [FastEmbed local inference](https://qdrant.github.io/fastembed/)
- [Python Decimal](https://docs.python.org/3.12/library/decimal.html)
- [Gemini structured output](https://ai.google.dev/gemini-api/docs/structured-output)
- [RapidOCR parameters](https://rapidai.github.io/RapidOCRDocs/)
- [Python concurrent.futures](https://docs.python.org/3.12/library/concurrent.futures.html)
- [OWASP file upload guidance](https://cheatsheetseries.owasp.org/cheatsheets/File_Upload_Cheat_Sheet.html)

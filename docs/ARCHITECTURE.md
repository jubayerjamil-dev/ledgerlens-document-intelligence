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

The worker uses a database transaction to claim one job, runs its parser in a separate process and commits the result atomically with validation and search data. A process lock prevents two instances from running the recovery step on the same workspace. Jobs interrupted mid-processing return to the queue on restart. React refreshes the list and open details periodically. Corrections carry the last observed record version and receive HTTP 409 if another reviewer has edited it.

## Database schema

| Object | Role |
| --- | --- |
| `documents` | File metadata and digest, upload time, current job status, errors, extracted text, processing duration |
| `invoices` | One or more records per document with source location, normalized JSON, validation issues, indexed normalized identity, and edit version |
| `events` | Ordered per-document history of ingestion, processing, recovery, corrections, and retries |
| `document_search` | SQLite FTS5 index of file names, raw text, structured fields, and domain concepts |
| `embeddings` | Optional local BGE document vectors for approximate semantic ranking by normalized dot product |

An invoice comparison joins equal normalized invoice numbers and supplier names. It shows divergences in dates, customer, subtotal, tax, total or currency. Missing fields surface as incomplete comparisons. This workflow handles PDF–PDF and PDF–spreadsheet matching and leaves uncertain identity matches for manual review.

## HTTP endpoints

| Method and path | Function |
| --- | --- |
| `GET /api/health` | Database connection and active extraction mode |
| `GET /api/documents` | Search and filter with `q`, `mode=keyword\|semantic`, `status`, and `offset` |
| `POST /api/documents` | Multipart upload using repeated `files` fields. Response lists accepted and rejected files. |
| `GET /api/documents/{id}` | Job status, extracted text excerpt, invoice data, validation, matching records, history |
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
- [OWASP file upload guidance](https://cheatsheetseries.owasp.org/cheatsheets/File_Upload_Cheat_Sheet.html)

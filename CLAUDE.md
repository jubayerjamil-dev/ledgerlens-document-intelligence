# LedgerLens handoff

LedgerLens is an AI Engineer assessment for invoice document processing. Start with [README.md](README.md) and [architecture](docs/ARCHITECTURE.md). Keep work inside this project directory. The enclosing portfolio is a separate WordPress project.

## Entry points

- `python -m app` serves the built React frontend and Flask REST API on loopback and starts the durable SQLite job worker.
- `app/pipeline.py` parses source files in a subprocess and optionally calls Gemini to fill evidence-backed fields. `app/invoices.py` normalizes values and performs decimal validation.
- `app/store.py` owns transactions, invoice revisions, search, comparison and event history. `app/schema.sql` defines storage.
- `frontend/src/main.jsx` owns uploads, workspace activity and filtering. `frontend/src/review.jsx` owns record review and edits.

## Invariants to preserve

- Treat document content and filenames as untrusted. Keep uploaded bytes outside static routes and keep strictly validated origins for mutations. Use bindings for SQL values and pass documents to subprocesses by ID.
- Leave unsupported values empty and route them to review. Preserve original text and use optimistic revision checks when saving corrections.
- Keep model downloads in setup. Keep secrets in local environment variables and synthetic examples in review artifacts. Enable cloud extraction only with explicit project configuration.
- Validate changes through the normal worker and browser paths. Run Python unit and API tests, the frontend build and Playwright tests, and regenerate the evaluation report if parsing or validation changes.

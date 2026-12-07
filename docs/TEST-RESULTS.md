# Test results

Recorded on 2026-12-07 on Windows 11 (4-core / 8-thread laptop CPU) with Python 3.12.10, Node.js 24.18.0 and local Chrome. Both suites use synthetic documents only.

## Python unit, pipeline, worker and API tests

Command: `.venv\Scripts\python.exe -m unittest discover -s tests -v`

**17 passed, 0 failed** in 34.0 s.

| Area | Test | What it proves |
| --- | --- | --- |
| Extraction | `test_invalid_and_uncertain_values` | Unreadable totals and ambiguous dates stay empty; amounts parse with currency codes |
| Extraction | `test_label_variants_and_first_valid_value` | `Invoice No.`, `Invoicedate:`, `Bill To:` on its own line, `VAT (15%)`, `Total Amount Due`; an invalid first `Total` line does not block a later valid one |
| Extraction | `test_ambiguous_values_stay_empty` | `04/05/2026` and documents naming two currencies stay empty; spreadsheet float artifacts normalize |
| AI extraction | `test_ai_does_not_accept_unsupported_values` | Gemini values absent from the source are rejected; the API key is sent in a header, not the URL |
| AI extraction | `test_ai_accepts_normalized_values_only_with_evidence` | `1234.56` is accepted for `$1,234.56` and `2026-03-17` for `17 Mar 2026`; an invented total and currency are rejected; thought parts are ignored |
| Validation | `test_validation_totals_and_line_items` | Subtotal + tax ≠ total, quantity × unit price ≠ amount, and line items ≠ subtotal are all flagged |
| Document processing and OCR | `test_all_readers_and_corrupt_input` | Digital PDF, scanned PDF, PNG, JPG, TIFF, XLSX (two sheets), XLS, CSV, varied layout, degraded scan and multi-row register; a corrupt PDF is rejected |
| Spreadsheets | `test_spreadsheet_continuation_and_summary_rows` | Semicolon CSV; continuation rows join the invoice above; a `Total` summary row is not an invoice |
| Progress | `test_progress_is_reported_for_multi_page_documents` | The parser reports page progress for multi-page PDFs |
| Worker | `test_stalled_parser_is_stopped` | A parser that makes no progress is killed at the stall limit |
| Worker | `test_progress_extends_the_deadline` | A parser that keeps advancing may run past the stall limit |
| API | `test_queue_processing_search_comparison_and_corrections` | Upload → queue → worker → review; PDF–spreadsheet difference; list summary; `active` filter; JSON export; keyword and related-concept search; correction with optimistic version check (409 on stale version) |
| API | `test_pdf_to_pdf_verification_compares_line_items` | PDF–PDF matching reports a line-item count difference |
| API | `test_type_check_job_failure_and_retry` | Signature mismatch → 422; path stripped from filename; corrupt job fails; retry → 202, then 409 |
| API | `test_origin_host_limits_and_headers` | Missing header or foreign origin → 403; foreign Host → 400; CSP and `no-store` headers; bad IDs and offsets |
| API | `test_public_mode_requires_credentials` | Public mode refuses to start without credentials and returns 401 without them |
| Storage | `test_existing_workspace_is_migrated` | Workspaces created before page progress gain the new columns |

```text
test_existing_workspace_is_migrated (test_app.APITests.test_existing_workspace_is_migrated) ... ok
test_origin_host_limits_and_headers (test_app.APITests.test_origin_host_limits_and_headers) ... ok
test_pdf_to_pdf_verification_compares_line_items (test_app.APITests.test_pdf_to_pdf_verification_compares_line_items) ... ok
test_public_mode_requires_credentials (test_app.APITests.test_public_mode_requires_credentials) ... ok
test_queue_processing_search_comparison_and_corrections (test_app.APITests.test_queue_processing_search_comparison_and_corrections) ... ok
test_type_check_job_failure_and_retry (test_app.APITests.test_type_check_job_failure_and_retry) ... ok
test_ai_accepts_normalized_values_only_with_evidence (test_app.InvoiceTests.test_ai_accepts_normalized_values_only_with_evidence) ... ok
test_ai_does_not_accept_unsupported_values (test_app.InvoiceTests.test_ai_does_not_accept_unsupported_values) ... ok
test_ambiguous_values_stay_empty (test_app.InvoiceTests.test_ambiguous_values_stay_empty) ... ok
test_invalid_and_uncertain_values (test_app.InvoiceTests.test_invalid_and_uncertain_values) ... ok
test_label_variants_and_first_valid_value (test_app.InvoiceTests.test_label_variants_and_first_valid_value) ... ok
test_validation_totals_and_line_items (test_app.InvoiceTests.test_validation_totals_and_line_items) ... ok
test_all_readers_and_corrupt_input (test_app.PipelineTests.test_all_readers_and_corrupt_input) ... ok
test_progress_is_reported_for_multi_page_documents (test_app.PipelineTests.test_progress_is_reported_for_multi_page_documents) ... ok
test_spreadsheet_continuation_and_summary_rows (test_app.PipelineTests.test_spreadsheet_continuation_and_summary_rows) ... ok
test_progress_extends_the_deadline (test_app.WorkerTests.test_progress_extends_the_deadline) ... ok
test_stalled_parser_is_stopped (test_app.WorkerTests.test_stalled_parser_is_stopped) ... ok

----------------------------------------------------------------------
Ran 17 tests in 34.023s

OK
```

## Browser tests (Playwright)

Command: `npm.cmd test` in `frontend/`. Playwright starts the real server and worker on port 8019 with an isolated workspace.

**2 passed, 1 skipped** in 8.9 s. The walkthrough recorder is skipped unless `LEDGER_RECORD=1`.

- **Upload, search and correct.** Uploads a CSV through the file input. The row shows the extracted invoice number. The drawer marks the flagged total and offers JSON export. An invalid date entered by the reviewer is reported as left empty. After the fix, the record becomes Ready and both corrections appear in history. No page errors are raised.
- **Mobile and keyboard.** The page fits a 360 px viewport without horizontal scrolling. The skip link is the first Tab stop, and the navigation menu opens with Enter and filters to failed jobs.

```text
Running 3 tests using 1 worker
  -  1 e2e\walkthrough.spec.js:9:1 › records the working document workspace
  ok 2 e2e\workspace.spec.js:3:1 › uploads, searches, and corrects a real invoice through the dashboard (4.7s)
  ok 3 e2e\workspace.spec.js:44:1 › mobile fits a 360px viewport and renders usable keyboard navigation (1.1s)

  1 skipped
  2 passed (8.9s)
```

## Evaluation

Measured extraction accuracy, timings, success and failure rates are in [EVALUATION.md](EVALUATION.md) (`python -m scripts.evaluate`).

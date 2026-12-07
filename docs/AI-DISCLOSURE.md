# AI-assisted development disclosure

OpenAI Codex assisted with assessment interpretation, architecture, implementation, UI design, test development, debugging, and documentation. The included evaluation numbers come from running the application against labeled synthetic documents. The walkthrough uses the running application and synthetic records. The candidate should review the code, run the demo, and be ready to discuss its design choices and limitations.

## Review pass with Claude Code

Anthropic's Claude Code (Claude Opus 5.5) then reviewed the project against the assessment brief. The development prompt, translated from Bengali, was:

> Review this carefully. Check whether the assessment document and everything in it has been followed, whether there are bugs, whether it is user-friendly, and whether each language and library is used according to its own official documentation. Find what needs improvement and implement it. Aim for the best possible result, decide yourself what to do, stay within the document's scope, and tell me if anything else (such as an API) is needed.

Changes from that pass:
- **OCR upscaling.** Small images are upscaled so OCR keeps word spaces.
- **More label variants.** The extractor reads `Invoicedate:`, `Bill To:` with the name on the next line, `VAT (10%)` and `Total Amount Due`. It keeps the first *valid* labeled value. A document-wide currency is used only when exactly one code appears.
- **Spreadsheet rows.** Float artifacts are normalized, continuation rows join their invoice, and summary rows are skipped.
- **Gemini evidence check.** Normalized amounts and dates are matched against the source text.
- **Long scans.** Parsers report page progress and the worker uses a no-progress timeout. Parallel OCR is opt-in.
- **Interface.** The dashboard shows an invoice summary, flag count and page progress. The review drawer highlights flagged fields, offers JSON export, and warns when a correction could not be parsed.
- **Cross verification.** Matches also compare line-item count and sum.
- **Tests and reports.** There are new tests, harder evaluation fixtures, test results and design-decision documentation.

All results were checked by running the unit, API and browser test suites and regenerating the evaluation.

## AI components and prompts

- RapidOCR applies an on-device OCR model to scans. BGE-small can generate on-device semantic search vectors.
- If configured, Gemini receives an invoice text excerpt and a JSON schema. The application keeps locally verified values, requires supporting source text for proposed additions, and still validates all results. Evidence matching is heuristic. High-risk financial decisions require human review.

The exact system prompt is in `app/pipeline.py` as `PROMPT`. It instructs the model to treat document text as untrusted, extract one invoice, return null for missing or ambiguous values, use explicit dates and currencies, preserve decimal strings, and avoid deriving values. The text excerpt and JSON schema are supplied separately. No external lookup or execution tools are available to that model.

The [local benchmark](EVALUATION.md) and [live Gemini-assisted benchmark](EVALUATION-GEMINI.md) report separate measured runs. Automated tests also mock the Gemini transport to verify schema construction and rejection of unsupported output.

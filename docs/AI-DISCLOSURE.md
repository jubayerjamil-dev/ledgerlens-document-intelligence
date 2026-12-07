# AI-assisted development disclosure

OpenAI Codex assisted with assessment interpretation, architecture, implementation, UI design, test development, debugging, and documentation. The included evaluation numbers come from running the application against labeled synthetic documents. The walkthrough uses the running application and synthetic records. The candidate should review the code, run the demo, and be ready to discuss its design choices and limitations.

## AI components and prompts

- RapidOCR applies an on-device OCR model to scans. BGE-small can generate on-device semantic search vectors.
- If configured, Gemini receives an invoice text excerpt and a JSON schema. The application keeps locally verified values, requires supporting source text for proposed additions, and still validates all results. Evidence matching is heuristic. High-risk financial decisions require human review.

The exact system prompt is in `app/pipeline.py` as `PROMPT`. It instructs the model to treat document text as untrusted, extract one invoice, return null for missing or ambiguous values, use explicit dates and currencies, preserve decimal strings, and avoid deriving values. The text excerpt and JSON schema are supplied separately. No external lookup or execution tools are available to that model.

The submission's measured extraction numbers use local mode. Automated tests mock the Gemini transport to verify schema construction and rejection of unsupported output. A live Gemini test requires a configured project key and model.

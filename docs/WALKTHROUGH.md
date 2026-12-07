# Recorded walkthrough

[Watch the LedgerLens walkthrough](ledgerlens-walkthrough.mp4) · [English captions](walkthrough.vtt)

This recording shows the running application with synthetic invoices in Chrome.

1. Upload a PDF, spreadsheet, scanned image, and deliberately corrupted PDF in one batch.
2. Open the invoice register and review the subtotal/tax mismatch and the matching PDF record.
3. Correct the total, confirm the PDF and spreadsheet agree, and inspect the audit history.
4. Search for the invoice number across documents.
5. Open the failed PDF and requeue it from the dashboard.

To record again on Windows, generate the fixtures from the project root with `.venv\Scripts\python.exe -m scripts.fixtures workspace/walkthrough-fixtures`. Install Playwright's recording support with `npx.cmd playwright install ffmpeg` in `frontend`, set `$env:LEDGER_RECORD='1'`, and run `npm.cmd test -- walkthrough.spec.js`. The spec creates `workspace/walkthrough.webm`. Use a fresh data folder for repeat recordings or change the recording workspace in the Playwright configuration so prior uploads do not appear in the new video.

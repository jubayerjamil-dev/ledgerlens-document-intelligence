# Recorded walkthrough

[Watch the LedgerLens walkthrough](ledgerlens-walkthrough.mp4) · [English captions](walkthrough.vtt)

This recording shows the running application with synthetic invoices in Chrome.

1. Upload six synthetic files in one batch and watch the eight-page scanned PDF report page progress.
2. Open the invoice register and review the highlighted total mismatch and the matching PDF record.
3. Correct the total, confirm the compared fields agree, download the JSON, and inspect the audit history.
4. Find documents by invoice number and by a related concept.
5. Open the failed PDF and requeue it.

To record again on Windows, run these commands from the project root:

```powershell
.venv\Scripts\python.exe -m scripts.fixtures workspace/walkthrough-fixtures
.venv\Scripts\python.exe -c "from pathlib import Path; from scripts.evaluate import scanned_pdf; scanned_pdf(Path('workspace/walkthrough-fixtures/Scanned-batch.pdf'), 8)"
Push-Location frontend
npm.cmd run build
npx.cmd playwright install ffmpeg
$env:LEDGER_RECORD='1'
npm.cmd test -- walkthrough.spec.js
Pop-Location
```

The test uses a fresh data folder and creates `workspace/walkthrough.webm`.

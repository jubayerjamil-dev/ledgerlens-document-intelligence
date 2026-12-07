# Verification results

Checks were run on the local Windows environment with Python 3.12 and Chrome.

| Verification | Result |
| --- | --- |
| `python -m unittest discover -s tests -v` | 8 passing tests covering file readers, OCR, corrupt files, financial validation, mocked Gemini, queue progression, API edits, duplicate matching, and request controls |
| `npm run build` | Vite production build completed |
| `npm test` | 2 passing Chrome tests covering upload, search, a saved correction, history, keyboard controls, and the 360 px mobile layout |
| Recorded walkthrough spec | Passed with live browser actions and synthetic fixtures |
| Local BGE semantic retrieval | Returned “Portable folding bicycle” for “collapsible bike” where keyword search found no matches. An unrelated query returned no matches. |
| `pip-audit -r requirements.txt` and `npm audit` | No known vulnerabilities reported by these scans when run |

See [evaluation](EVALUATION.md) for extraction accuracy and processing measurements. The OCR fixture test verifies invoice identification. Field-level differences are tracked separately in that evaluation. Gemini network execution and deployment behind a public HTTPS origin require environment-specific verification.

import io
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
import unittest
from unittest.mock import patch

from app.invoices import amount, from_text, normalize_date, validate
from app.pipeline import Progress, ai_extract, process
from app.server import create_app
from app.worker import read_progress, run_one, supervise
from scripts.fixtures import digital_pdf, invoice, make


REQUEST_HEADERS = {"X-LedgerLens": "1", "Origin": "http://localhost"}


class InvoiceTests(unittest.TestCase):
    def test_invalid_and_uncertain_values(self):
        record = from_text("Invoice number: R-12\nDate: 04/05/2026\nTotal: unknown\nTax: $0")
        self.assertEqual(record["number"], "R-12")
        self.assertIsNone(record["date"])
        self.assertIsNone(record["total"])
        self.assertEqual(record["tax"], "0")
        self.assertIsNone(amount("NaN"))
        self.assertEqual(amount("USD 1,234.56"), "1234.56")
        self.assertEqual(normalize_date("17/03/2026"), "2026-03-17")
        self.assertTrue(validate(record))

    def test_validation_totals_and_line_items(self):
        data = invoice(1, "150")
        data["line_items"][0]["amount"] = "40"
        self.assertEqual({item["code"] for item in validate(data)},
                         {"total_mismatch", "item_mismatch", "subtotal_mismatch"})

    def test_label_variants_and_first_valid_value(self):
        record = from_text("\n".join([
            "From the desk of accounts", "Invoice No. A-77", "Invoicedate:17-Mar-2026", "Total tax: 15.00",
            "Total: n/a", "Total Amount Due: 115.00", "Bill To:", "Birch Studio", "Supplier: Cedar Supply",
            "VAT (15%): 15.00", "Sub-total: EUR 100.00",
        ]))
        self.assertEqual((record["number"], record["date"], record["customer"], record["supplier"]),
                         ("A-77", "2026-03-17", "Birch Studio", "Cedar Supply"))
        self.assertEqual((record["subtotal"], record["tax"], record["total"], record["currency"]),
                         ("100.00", "15.00", "115.00", "EUR"))

    def test_ambiguous_values_stay_empty(self):
        record = from_text("Invoice number: Z-1\nDate: 04/05/2026\nTotal: USD 10.00\nSubtotal: EUR 9.00")
        self.assertIsNone(record["date"])
        self.assertEqual(record["currency"], "USD")  # The first money line with an explicit code wins.
        self.assertIsNone(from_text("Prices in USD or EUR\nTotal: 5.00")["currency"])
        self.assertEqual(from_text("Amounts in CAD\nTotal: 5.00")["currency"], "CAD")
        self.assertEqual(amount(121.00000000000001), "121")
        self.assertEqual(amount("USD1,234.56"), "1234.56")
        self.assertIsNone(amount(float("nan")))
        self.assertEqual(normalize_date("2026.03.17"), "2026-03-17")
        self.assertIsNone(normalize_date("31/31/2026"))

    def test_ai_accepts_normalized_values_only_with_evidence(self):
        model = {"number": "B-9", "date": "2026-03-17", "supplier": "Cedar Supply", "customer": None,
                 "subtotal": "1234.56", "tax": "0", "total": "9999.00", "currency": "EUR",
                 "line_items": [{"description": "Desk", "quantity": "1", "unit_price": "1234.56", "amount": "1234.56"}]}
        reply = {"candidates": [{"content": {"parts": [{"text": "draft", "thought": True}, {"text": json.dumps(model)}]}}]}
        source = "Invoice B-9 issued 17 Mar 2026 by Cedar Supply\nDesk 1 $1,234.56 $1,234.56\nNet amount $1,234.56 Tax 0"
        with patch.dict(os.environ, {"LEDGER_GEMINI_KEY": "test-only", "LEDGER_GEMINI_MODEL": "test-model"}):
            with patch("app.pipeline.urlopen") as urlopen:
                urlopen.return_value.__enter__.return_value.read.return_value = json.dumps(reply).encode()
                result = ai_extract(source, from_text(""))
        self.assertEqual((result["date"], result["subtotal"], result["supplier"]), ("2026-03-17", "1234.56", "Cedar Supply"))
        self.assertIsNone(result["total"])  # 9999.00 does not appear in the source.
        self.assertIsNone(result["currency"])  # EUR is not stated.
        self.assertEqual(len(result["line_items"]), 1)

    def test_ai_does_not_accept_unsupported_values(self):
        model = {"supplier": "Invented Party", "number": "A-112", "line_items": []}
        reply = {"candidates": [{"content": {"parts": [{"text": json.dumps(model)}]}}]}
        with patch.dict(os.environ, {"LEDGER_GEMINI_KEY": "test-only", "LEDGER_GEMINI_MODEL": "test-model"}):
            with patch("app.pipeline.urlopen") as urlopen:
                urlopen.return_value.__enter__.return_value.read.return_value = json.dumps(reply).encode()
                result = ai_extract("Shown invoice A-112", from_text(""))
                request = urlopen.call_args.args[0]
                self.assertNotIn("test-only", request.full_url)
                self.assertIn("responseJsonSchema", json.loads(request.data)["generationConfig"])
        self.assertEqual(result["number"], "A-112")
        self.assertIsNone(result["supplier"])


class PipelineTests(unittest.TestCase):
    def test_all_readers_and_corrupt_input(self):
        with TemporaryDirectory() as directory:
            cases = make(directory)
            for case in cases:
                with self.subTest(case=case.path.name):
                    if case.expected_failure:
                        with self.assertRaises(Exception):
                            process(case.path)
                        continue
                    result = process(case.path)
                    self.assertEqual([entry["invoice"]["number"] for entry in result["records"]],
                                     [item["number"] for item in case.expected], result)


    def test_spreadsheet_continuation_and_summary_rows(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "register.csv"
            path.write_text("\n".join([
                "Invoice number;Supplier;Total;Description;Quantity;Unit price;Amount",
                "R-1;Cedar;30;Paper;1;10;10", ";;;Pens;2;10;20", "R-2;Cedar;5;Tape;1;5;5", "Total;;35;;;;",
            ]), encoding="utf-8")
            records = process(path)["records"]
        self.assertEqual([record["invoice"]["number"] for record in records], ["R-1", "R-2"])
        self.assertEqual([item["description"] for item in records[0]["invoice"]["line_items"]], ["Paper", "Pens"])

    def test_progress_is_reported_for_multi_page_documents(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "pages.pdf"
            digital_pdf(path, [invoice(1)], pages=4)
            progress = Path(directory) / "progress"
            process(path, Progress(progress))
            self.assertEqual(read_progress(progress), (4, 4))


class WorkerTests(unittest.TestCase):
    def test_stalled_parser_is_stopped(self):
        with TemporaryDirectory() as directory:
            child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
            started = time.perf_counter()
            with self.assertRaises(subprocess.TimeoutExpired):
                supervise(child, Path(directory) / "missing", lambda *_: None, stall_limit=0.5, poll=0.05)
            self.assertIsNotNone(child.poll())
            self.assertLess(time.perf_counter() - started, 10)

    def test_progress_extends_the_deadline(self):
        script = ("import sys, time, os\n"
                  "for page in range(1, 6):\n"
                  "    time.sleep(0.3)\n"
                  "    open(sys.argv[1] + '.tmp', 'w').write(f'{page} 5')\n"
                  "    for attempt in range(20):\n"
                  "        try:\n"
                  "            os.replace(sys.argv[1] + '.tmp', sys.argv[1]); break\n"
                  "        except OSError:\n"
                  "            time.sleep(0.01)\n")
        with TemporaryDirectory() as directory:
            progress = Path(directory) / "progress"
            seen = []
            child = subprocess.Popen([sys.executable, "-c", script, str(progress)])
            # Total runtime exceeds the stall limit, but each page arrives within it.
            self.assertEqual(supervise(child, progress, lambda *pair: seen.append(pair), stall_limit=1.2, poll=0.05), 0)
            self.assertEqual(seen[-1], (5, 5))


class APITests(unittest.TestCase):
    def setUp(self):
        self.folder = TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.app = create_app(Path(self.folder.name) / "data")
        self.store = self.app.extensions["ledger_store"]
        self.client = self.app.test_client()

    def upload(self, data, name, status=202):
        response = self.client.post("/api/documents", data={"files": (io.BytesIO(data), name)}, headers=REQUEST_HEADERS)
        self.assertEqual(response.status_code, status, response.get_json())
        return response.get_json()

    def finish_jobs(self):
        while job := self.store.claim():
            run_one(self.store, job, 30)

    def test_queue_processing_search_comparison_and_corrections(self):
        samples = make(Path(self.folder.name) / "fixtures", formats=False)
        pdf_id, csv_id = [self.upload(sample.path.read_bytes(), sample.path.name)["accepted"][0]["id"] for sample in samples]
        self.assertEqual(self.client.get(f"/api/documents/{pdf_id}").json["status"], "queued")
        self.finish_jobs()
        pdf = self.client.get(f"/api/documents/{pdf_id}").json
        self.assertEqual(pdf["status"], "review")
        match = pdf["records"][0]["matches"][0]
        self.assertEqual((match["document_id"], match["kind"]), (csv_id, "PDF–spreadsheet"))
        self.assertEqual(match["differences"], [{"field": "total", "this": "110.00", "other": "120.00"}])
        listing = self.client.get("/api/documents").json
        summary = {doc["id"]: (doc["number"], doc["supplier"], doc["record_count"]) for doc in listing["documents"]}
        self.assertEqual(summary[pdf_id], ("LL-0101", "Cedar Supply", 2))
        self.assertEqual(self.client.get("/api/documents?status=active").json["total"], 0)
        export = self.client.get(f"/api/documents/{pdf_id}/export")
        self.assertIn("attachment", export.headers["Content-Disposition"])
        self.assertEqual([item["number"] for item in export.json["invoices"]], ["LL-0101", "LL-0102"])
        self.assertEqual(export.json["invoices"][0]["matches"][0]["kind"], "PDF–spreadsheet")
        self.assertEqual(self.client.get("/api/documents?q=LL-0101").json["total"], 2)
        self.assertEqual(self.client.get("/api/documents?q=courier").json["total"], 0)
        self.assertEqual(self.client.get("/api/documents?q=courier&mode=semantic").json["total"], 2)
        csv = self.client.get(f"/api/documents/{csv_id}").json
        record = csv["records"][0]
        endpoint = f"/api/documents/{csv_id}/invoices/{record['id']}"
        body = {"invoice": {**record["invoice"], "total": "110.00"}, "version": record["version"]}
        response = self.client.patch(endpoint, json=body, headers=REQUEST_HEADERS)
        self.assertEqual(response.status_code, 200, response.json)
        self.assertEqual(response.json["events"][0]["action"], "Invoice corrected")
        self.assertEqual(response.json["records"][0]["matches"][0]["differences"], [])
        self.assertEqual(self.client.patch(endpoint, json=body, headers=REQUEST_HEADERS).status_code, 409)

    def test_pdf_to_pdf_verification_compares_line_items(self):
        folder = Path(self.folder.name)
        split = invoice(5)
        split["line_items"] = [{"description": "Laptop stand", "quantity": "1", "unit_price": "50.00", "amount": "50.00"}] * 2
        digital_pdf(folder / "a.pdf", [invoice(5)])
        digital_pdf(folder / "b.pdf", [split])
        first = self.upload((folder / "a.pdf").read_bytes(), "a.pdf")["accepted"][0]["id"]
        second = self.upload((folder / "b.pdf").read_bytes(), "b.pdf")["accepted"][0]["id"]
        self.finish_jobs()
        match = self.client.get(f"/api/documents/{first}").json["records"][0]["matches"][0]
        self.assertEqual((match["document_id"], match["kind"]), (second, "PDF–PDF"))
        self.assertEqual(match["differences"], [{"field": "line_items", "this": "1 item · 100.00", "other": "2 items · 100.00"}])

    def test_existing_workspace_is_migrated(self):
        import sqlite3
        from app.store import Store

        root = Path(self.folder.name) / "legacy"
        root.mkdir()
        db = sqlite3.connect(root / "ledger.sqlite3")
        db.execute("""CREATE TABLE documents (id TEXT PRIMARY KEY, name TEXT NOT NULL, extension TEXT NOT NULL,
                      size INTEGER NOT NULL, sha256 TEXT NOT NULL, status TEXT NOT NULL, error TEXT,
                      notes TEXT NOT NULL DEFAULT '[]', created TEXT NOT NULL, updated TEXT NOT NULL,
                      duration_ms INTEGER, text TEXT NOT NULL DEFAULT '')""")
        db.commit()
        db.close()
        store = Store(root)
        with store.connect() as db:
            columns = {row[1] for row in db.execute("PRAGMA table_info(documents)")}
        self.assertTrue({"progress_done", "progress_total"} <= columns)

    def test_type_check_job_failure_and_retry(self):
        self.upload(b"not a pdf", "../invalid.pdf", 422)
        doc_id = self.upload(b"%PDF-1.7\ncorrupt", "../invalid.pdf")["accepted"][0]["id"]
        self.finish_jobs()
        document = self.client.get(f"/api/documents/{doc_id}").json
        self.assertEqual(document["name"], "invalid.pdf")
        self.assertEqual(document["status"], "failed")
        self.assertEqual(self.client.post(f"/api/documents/{doc_id}/retry", headers=REQUEST_HEADERS).status_code, 202)
        self.assertEqual(self.client.post(f"/api/documents/{doc_id}/retry", headers=REQUEST_HEADERS).status_code, 409)

    def test_origin_host_limits_and_headers(self):
        self.assertEqual(self.client.post("/api/documents").status_code, 403)
        self.assertEqual(self.client.post("/api/documents", headers={
            "X-LedgerLens": "1", "Origin": "https://unrelated.example"}).status_code, 403)
        self.assertEqual(self.client.get("/api/documents", headers={"Host": "unrelated.example"}).status_code, 400)
        response = self.client.get("/api/documents")
        self.assertIn("frame-ancestors 'none'", response.headers["Content-Security-Policy"])
        self.assertEqual(response.headers["Cache-Control"], "no-store")
        self.assertEqual(self.client.get("/api/documents?offset=bad").status_code, 400)
        self.assertEqual(self.client.get("/api/documents/not-a-document").status_code, 404)

    def test_public_mode_requires_credentials(self):
        with patch.dict(os.environ, {"LEDGER_PUBLIC_ORIGIN": "https://demo.example.com", "LEDGER_AUTH_USER": "",
                                     "LEDGER_AUTH_PASSWORD": ""}):
            with self.assertRaises(ValueError):
                create_app()
        with patch.dict(os.environ, {"LEDGER_PUBLIC_ORIGIN": "https://demo.example.com",
                                     "LEDGER_AUTH_USER": "reviewer", "LEDGER_AUTH_PASSWORD": "test-password-only"}):
            client = create_app(Path(self.folder.name) / "public").test_client()
            self.assertEqual(client.get("/api/health", base_url="https://demo.example.com").status_code, 401)
            self.assertEqual(client.get("/api/health", base_url="https://demo.example.com",
                                        auth=("reviewer", "test-password-only")).status_code, 200)


if __name__ == "__main__":
    unittest.main()

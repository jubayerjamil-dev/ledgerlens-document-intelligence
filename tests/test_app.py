import io
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from app.invoices import amount, from_text, normalize_date, validate
from app.pipeline import ai_extract, process
from app.server import create_app
from app.worker import run_one
from scripts.fixtures import invoice, make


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

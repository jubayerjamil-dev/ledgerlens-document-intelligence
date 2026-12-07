"""Measure extraction through the same subprocess worker used by the application."""
from argparse import ArgumentParser
from collections import Counter
from decimal import Decimal
from hashlib import sha256
import os
from pathlib import Path
import platform
import shutil
from statistics import mean, median
from tempfile import TemporaryDirectory
from uuid import uuid4

from dotenv import load_dotenv
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen.canvas import Canvas

from app.invoices import ITEM_KEYS, LABELS, MONEY
from app.store import Store
from app.pipeline import ocr_workers
from app.worker import run_one
from scripts.fixtures import Case, digital_pdf, image_for, invoice, lines, make


ROOT = Path(__file__).resolve().parents[1]


def equal(value, expected, numeric=False):
    if value is None or expected is None:
        return value == expected
    return Decimal(value) == Decimal(expected) if numeric else str(value).casefold() == str(expected).casefold()


def score(extracted, expected):
    fields = Counter()
    totals = Counter()
    by_number = {record["invoice"]["number"]: record["invoice"] for record in extracted if record["invoice"]["number"]}
    for reference in expected:
        actual = by_number.get(reference["number"], {})
        for field in LABELS:
            fields[field] += equal(actual.get(field), reference[field], field in MONEY)
            totals[field] += 1
        rows = actual.get("line_items", [])
        for index, item in enumerate(reference["line_items"]):
            for key in ITEM_KEYS:
                value = rows[index].get(key) if index < len(rows) else None
                fields["line_items"] += equal(value, item[key], key != "description")
                totals["line_items"] += 1
    return fields, totals


def measure(store, path):
    doc_id = uuid4().hex
    target = store.uploads / (doc_id + path.suffix)
    shutil.copyfile(path, target)
    digest = sha256(path.read_bytes()).hexdigest()
    store.save([(doc_id, path.name, path.suffix, path.stat().st_size, digest)])
    run_one(store, store.claim(), 900)
    return store.detail(doc_id)


def scanned_pdf(path, pages):
    pdf = Canvas(str(path), invariant=True)
    for number in range(pages):
        pdf.drawImage(ImageReader(image_for(invoice(500 + number))), 20, 347, width=560, height=360)
        pdf.showPage()
    pdf.save()
    return [invoice(500 + number) for number in range(pages)]


def main():
    parser = ArgumentParser()
    parser.add_argument("--output", default=ROOT / "docs" / "EVALUATION.md", type=Path)
    parser.add_argument("--scan-pages", default=10, type=int, help="Pages in the scanned-PDF throughput benchmark")
    parser.add_argument("--gemini", action="store_true", help="Run with the configured live Gemini API")
    args = parser.parse_args()
    gemini = args.gemini
    if gemini:
        load_dotenv(ROOT / ".env")
        if not all(os.environ.get(key, "").strip() for key in ("LEDGER_GEMINI_KEY", "LEDGER_GEMINI_MODEL")):
            parser.error("--gemini requires LEDGER_GEMINI_KEY and LEDGER_GEMINI_MODEL in .env or the environment")
    else:
        os.environ.pop("LEDGER_GEMINI_KEY", None)
        os.environ.pop("LEDGER_GEMINI_MODEL", None)
    mode = (f"Gemini-assisted extraction (`{os.environ['LEDGER_GEMINI_MODEL']}`) for incomplete local results"
            if gemini else "the local extraction configuration (no cloud model)")
    with TemporaryDirectory() as temporary:
        folder = Path(temporary)
        store = Store(folder / "workspace")
        cases = make(folder / "samples")
        if gemini:
            sample = folder / "Gemini-assisted.pdf"
            expected = invoice(112)
            pdf = Canvas(str(sample), invariant=True)
            block = pdf.beginText(60, 760)
            block.setLeading(22)
            for line in lines(expected):
                block.textLine(line.replace("Customer:", "Purchaser of record:"))
            pdf.drawText(block)
            pdf.save()
            cases.append(Case(sample, [expected]))
        fields, totals = Counter(), Counter()
        rows, durations = [], []
        accepted = valid = expected_failures = 0
        gemini_records = gemini_fallbacks = 0
        for case in cases:
            doc = measure(store, case.path)
            gemini_records += sum(record["method"] == "Local + Gemini" for record in doc["records"])
            gemini_fallbacks += sum(note.startswith("Gemini unavailable") for note in doc["notes"])
            good, count = score(doc["records"], case.expected)
            fields.update(good)
            totals.update(count)
            success = doc["status"] != "failed"
            accepted += success
            valid += success and not case.expected_failure
            expected_failures += int(case.expected_failure and not success)
            duration = doc["duration_ms"] / 1000
            durations.append(duration)
            rows.append(f"| {case.path.name} | {doc['status']} | {len(doc['records'])} | "
                        f"{sum(good.values())}/{sum(count.values())} | {duration:.3f} |")
        if gemini and not gemini_records:
            parser.exit(1, "No live Gemini response was used. Check the API key, model access, quota and internet connection. No report was replaced.\n")
        large = folder / "Samples-1000-pages.pdf"
        digital_pdf(large, [invoice(900)], pages=1000)
        benchmark = measure(store, large)
        matches, count = score(benchmark["records"], [invoice(900)])
        scan = folder / f"Scanned-{args.scan_pages}-pages.pdf"
        scan_expected = scanned_pdf(scan, args.scan_pages)
        scanned = measure(store, scan)
        scan_good, scan_count = score(scanned["records"], scan_expected)
        per_page = scanned["duration_ms"] / 1000 / args.scan_pages
        non_corrupt = sum(not case.expected_failure for case in cases)
        overall = sum(fields.values()) / sum(totals.values())
        review = sum(1 for row in rows if "| review |" in row)
        report = [
            "# Evaluation", "",
            f"Measured on {platform.system()} ({os.cpu_count()} logical CPUs) with Python {platform.python_version()} using {mode}.",
            "Inputs were generated from labeled synthetic invoices. Each timing starts at worker launch and includes subprocess startup, parsing and OCR where needed. "
            "It excludes upload, queue wait, vector indexing and UI rendering. The figures describe this synthetic dataset.", "",
            f"- Field and line-item value accuracy **{sum(fields.values())}/{sum(totals.values())} ({overall:.1%})**.",
            f"- Parse success **{accepted}/{len(cases)} ({accepted/len(cases):.1%})** across all fixtures and **{valid}/{non_corrupt} ({valid/non_corrupt:.1%})** across intact fixtures.",
            f"- Job failure **{len(cases)-accepted}/{len(cases)} ({(len(cases)-accepted)/len(cases):.1%})**, with **{expected_failures}** expected corrupt-file rejection.",
            f"- Mean worker time **{mean(durations):.3f} s** and median **{median(durations):.3f} s**.",
            f"- **{review}** parsed documents were routed to manual review because a value was missing, unverifiable or inconsistent.", "",
            *([f"- Records that used a live Gemini response **{gemini_records}**. Documents reporting a Gemini fallback **{gemini_fallbacks}**.",
               "- This run adds an invoice with a buyer label outside the local parser's rules to exercise Gemini. Its aggregate includes that extra fixture.", ""] if gemini else []),
            "| Fixture | Outcome | Invoice records | Correct values | Worker seconds |",
            "| --- | --- | ---: | ---: | ---: |", *rows, "",
            "Correct values are scored against explicit ground truth. Invoice fields are matched by invoice number, then line items by position. "
            "Amounts are compared as decimals and text is case-insensitive. Validation flags indicate review and still count as parsed documents.", "",
            "| Field | Correct | Expected |", "| --- | ---: | ---: |",
            *[f"| {field.replace('_', ' ')} | {fields[field]} | {total} |" for field, total in totals.items()], "",
            "## Large digital PDF", "",
            f"A synthetic 1,000-page PDF ({large.stat().st_size:,} bytes) with one invoice and 999 text appendix pages reached **{benchmark['status']}** "
            f"in **{benchmark['duration_ms'] / 1000:.3f} s** with **{sum(matches.values())}/{sum(count.values())}** correct invoice values.", "",
            "## Scanned PDF throughput", "",
            f"A synthetic {args.scan_pages}-page image-only PDF (one invoice per page) reached **{scanned['status']}** in "
            f"**{scanned['duration_ms'] / 1000:.1f} s** (**{per_page:.2f} s per page**, {ocr_workers()} OCR process) with "
            f"**{sum(scan_good.values())}/{sum(scan_count.values())}** correct values. "
            f"At that rate a 1,000-page scan would take roughly **{per_page * 1000 / 60:.0f} minutes**. This is an extrapolation, not a measurement. "
            "Long scans stay alive while pages advance: the worker stops a parser only when it makes no page progress for `LEDGER_JOB_TIMEOUT` seconds, "
            "and reviewers see page progress in the dashboard. On servers with more cores, `LEDGER_OCR_WORKERS` enables parallel OCR processes; "
            "on the 4-core test laptop it did not improve throughput, so it is off by default.", "",
            "Reproduce the local benchmark with `python -m scripts.evaluate`. To measure Gemini-assisted extraction separately, configure `.env` and run `python -m scripts.evaluate --gemini --output docs/EVALUATION-GEMINI.md`.", "",
        ]
        args.output.write_text("\n".join(report), encoding="utf-8", newline="\n")
        print(f"Wrote {args.output}: {sum(fields.values())}/{sum(totals.values())} correct values")


if __name__ == "__main__":
    main()

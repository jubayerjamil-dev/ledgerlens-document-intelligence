"""Measure extraction through the same subprocess worker used by the application."""
from argparse import ArgumentParser
from collections import Counter
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
import platform
import shutil
from statistics import mean, median
from tempfile import TemporaryDirectory
from uuid import uuid4

from app.invoices import ITEM_KEYS, LABELS, MONEY
from app.store import Store
from app.worker import run_one
from scripts.fixtures import digital_pdf, invoice, make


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


def main():
    parser = ArgumentParser()
    parser.add_argument("--output", default=ROOT / "docs" / "EVALUATION.md", type=Path)
    args = parser.parse_args()
    with TemporaryDirectory() as temporary:
        folder = Path(temporary)
        store = Store(folder / "workspace")
        cases = make(folder / "samples")
        fields, totals = Counter(), Counter()
        rows, durations = [], []
        accepted = valid = expected_failures = 0
        for case in cases:
            doc = measure(store, case.path)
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
        large = folder / "Samples-1000-pages.pdf"
        digital_pdf(large, [invoice(900)], pages=1000)
        benchmark = measure(store, large)
        matches, count = score(benchmark["records"], [invoice(900)])
        non_corrupt = sum(not case.expected_failure for case in cases)
        overall = sum(fields.values()) / sum(totals.values())
        report = [
            "# Evaluation", "",
            f"Measured on {platform.system()} with Python {platform.python_version()} using the local extraction configuration.",
            "Inputs were generated from labeled synthetic invoices. Each timing starts at worker launch and includes subprocess startup, parsing and OCR where needed. "
            "It excludes upload, queue wait, vector indexing and UI rendering. Cloud model accuracy and real customer documents require a separate evaluation.", "",
            f"- Field and line-item value accuracy **{sum(fields.values())}/{sum(totals.values())} ({overall:.1%})**.",
            f"- Parse success **{accepted}/{len(cases)} ({accepted/len(cases):.1%})** across all fixtures and **{valid}/{non_corrupt} ({valid/non_corrupt:.1%})** across intact fixtures.",
            f"- Job failure **{len(cases)-accepted}/{len(cases)} ({(len(cases)-accepted)/len(cases):.1%})**, with **{expected_failures}** expected corrupt-file rejection.",
            f"- Mean worker time **{mean(durations):.3f} s** and median **{median(durations):.3f} s**.", "",
            "| Fixture | Outcome | Invoice records | Correct values | Worker seconds |",
            "| --- | --- | ---: | ---: | ---: |", *rows, "",
            "Correct values are scored against explicit ground truth. Invoice fields are matched by invoice number, then line items by position. "
            "Amounts are compared as decimals and text is case-insensitive. Validation flags indicate review and still count as parsed documents.", "",
            "| Field | Correct | Expected |", "| --- | ---: | ---: |",
            *[f"| {field.replace('_', ' ')} | {fields[field]} | {total} |" for field, total in totals.items()], "",
            "## Large digital PDF", "",
            f"A synthetic 1,000-page PDF ({large.stat().st_size:,} bytes) with one invoice and 999 text appendix pages reached **{benchmark['status']}** "
            f"in **{benchmark['duration_ms'] / 1000:.3f} s** with **{sum(matches.values())}/{sum(count.values())}** correct invoice values. "
            "A 1,000-page scan would require substantially more OCR work. It was outside this benchmark.", "",
            "Reproduce with `python -m scripts.evaluate`.", "",
        ]
        args.output.write_text("\n".join(report), encoding="utf-8", newline="\n")
        print(f"Wrote {args.output}: {sum(fields.values())}/{sum(totals.values())} correct values")


if __name__ == "__main__":
    main()

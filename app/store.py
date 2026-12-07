from contextlib import contextmanager
from datetime import datetime, timezone
from decimal import Decimal
import json
from pathlib import Path
import re
import sqlite3

from .invoices import issue, key_for, normalize, validate
from .semantic import Embeddings


STATUSES = ("queued", "processing", "ready", "review", "failed")
TOPICS = {
    "procurement": "procurement purchasing purchase order requisition acquisition sourcing",
    "logistics": "logistics freight shipping shipment delivery courier transportation dispatch",
    "taxation": "taxation tax taxes vat gst levy duties duty",
    "computing": "computing laptop computer notebook workstation desktop pc",
    "subscription": "subscription membership recurring renewal licence license saas",
    "maintenance": "maintenance repair service servicing upkeep",
    "hospitality": "hospitality lodging accommodation hotel guesthouse",
    "consulting": "consulting consultant consultancy advisory professional",
    "stationery": "stationery paper pencil pen office supplies",
    "settlement": "settlement payment payable remittance balance disbursement",
}
TOPIC_TERMS = {key: set(words.split()) for key, words in TOPICS.items()}
COMPARE_FIELDS = ("date", "customer", "subtotal", "tax", "total", "currency")
SPREADSHEETS = {".csv", ".xlsx", ".xls"}


def now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def concepts(text):
    terms = set(re.findall(r"[^\W_]+", text.casefold()))
    return " ".join(topic for topic, words in TOPIC_TERMS.items() if terms & words)


def fts_query(text, mode):
    terms = re.findall(r"[^\W_]+", text.casefold())[:12]
    quoted = [f'"{term}"' for term in terms]
    keyword = " AND ".join(f"{{name content invoice_fields}} : {term}*" for term in quoted)
    topics = concepts(" ".join(terms)).split()
    semantic = " OR ".join(f'concepts : "{topic}"' for topic in topics)
    return " OR ".join(value for value in (keyword, semantic if mode == "semantic" else "") if value)


def event(db, doc_id, action, detail=None):
    db.execute("INSERT INTO events(document_id, happened_at, action, detail) VALUES (?, ?, ?, ?)",
               (doc_id, now(), action, detail))


def pairs(db, doc_id):
    return db.execute("""
        SELECT a.id AS invoice_id, b.document_id, b.id AS match_id, b.data, d.name, d.extension
        FROM invoices a JOIN invoices b
            ON a.number_key = b.number_key AND a.supplier_key = b.supplier_key AND a.id != b.id
        JOIN documents d ON d.id = b.document_id
        WHERE a.document_id = ? ORDER BY d.created, b.id LIMIT 500
    """, (doc_id,)).fetchall()


def item_summary(items):
    """Line items compared across documents by count and exact decimal sum."""
    if not items:
        return None, None
    amounts = [Decimal(item["amount"]) for item in items if item["amount"] is not None]
    total = sum(amounts) if len(amounts) == len(items) else None
    label = f"{len(items)} {'item' if len(items) == 1 else 'items'} · "
    return (len(items), total), label + (format(total, "f") if total is not None else "incomplete amounts")


def index_document(db, doc_id):
    doc = db.execute("SELECT name, text FROM documents WHERE id = ?", (doc_id,)).fetchone()
    invoices = db.execute("SELECT data FROM invoices WHERE document_id = ?", (doc_id,))
    fields = " ".join(" ".join(str(value) for value in json.loads(row["data"]).values() if value is not None)
                      for row in invoices)
    db.execute("DELETE FROM document_search WHERE document_id = ?", (doc_id,))
    db.execute("INSERT INTO document_search VALUES (?, ?, ?, ?, ?)",
               (doc_id, doc["name"], doc["text"], fields, concepts(f'{doc["text"]} {fields}')))


class Store:
    def __init__(self, root):
        self.root = Path(root).resolve()
        self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.uploads = self.root / "uploads"
        self.uploads.mkdir(mode=0o700, exist_ok=True)
        self.database = self.root / "ledger.sqlite3"
        self.embeddings = Embeddings(self.root)
        db = sqlite3.connect(self.database, timeout=15)
        try:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript(Path(__file__).with_name("schema.sql").read_text(encoding="utf-8"))
            columns = {row[1] for row in db.execute("PRAGMA table_info(documents)")}
            for column in ("progress_done", "progress_total"):
                if column not in columns:  # Workspaces created before page progress existed.
                    db.execute(f"ALTER TABLE documents ADD COLUMN {column} INTEGER")
            db.commit()
        finally:
            db.close()

    @contextmanager
    def connect(self, write=False):
        db = sqlite3.connect(self.database, timeout=15, isolation_level=None)
        db.row_factory = sqlite3.Row
        try:
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()

    def save(self, files):
        with self.connect(write=True) as db:
            if db.execute("SELECT count(*) FROM documents WHERE status IN ('queued','processing')").fetchone()[0] + len(files) > 100:
                return False
            if db.execute("SELECT coalesce(sum(size),0) FROM documents").fetchone()[0] + sum(file[3] for file in files) > 2_000_000_000:
                return False
            for doc_id, name, ext, size, digest in files:
                timestamp = now()
                db.execute("""INSERT INTO documents (id, name, extension, size, sha256, status, created, updated)
                              VALUES (?, ?, ?, ?, ?, 'queued', ?, ?)""",
                           (doc_id, name, ext, size, digest, timestamp, timestamp))
                index_document(db, doc_id)
                event(db, doc_id, "Uploaded")
        return True

    def recover(self):
        with self.connect(write=True) as db:
            for row in db.execute("SELECT id FROM documents WHERE status = 'processing'").fetchall():
                db.execute("UPDATE documents SET status = 'queued', updated = ? WHERE id = ?", (now(), row["id"]))
                event(db, row["id"], "Recovered after restart")

    def claim(self):
        with self.connect(write=True) as db:
            row = db.execute("SELECT id, extension FROM documents WHERE status = 'queued' ORDER BY created, id LIMIT 1").fetchone()
            if row:
                db.execute("""UPDATE documents SET status = 'processing', progress_done = NULL, progress_total = NULL,
                              updated = ? WHERE id = ?""", (now(), row["id"]))
                event(db, row["id"], "Processing started")
            return row

    def progress(self, doc_id, done, total):
        with self.connect(write=True) as db:
            db.execute("""UPDATE documents SET progress_done = ?, progress_total = ?
                          WHERE id = ? AND status = 'processing'""", (done, total, doc_id))

    def finish(self, doc_id, output, duration):
        error = output.get("error")
        vector = None
        if not error and self.embeddings.available:
            with self.connect() as db:
                name = db.execute("SELECT name FROM documents WHERE id = ?", (doc_id,)).fetchone()[0]
            vector = self.embeddings.document(name, output["records"], output["text"])
        with self.connect(write=True) as db:
            if error:
                db.execute("UPDATE documents SET status = 'failed', error = ?, duration_ms = ?, updated = ? WHERE id = ?",
                           (error, duration, now(), doc_id))
                event(db, doc_id, "Processing failed", error)
                return
            records = []
            for result in output["records"]:
                data = result["invoice"]
                number_key, supplier_key = key_for(data) or (None, None)
                records.append((doc_id, result["source"], result["method"], number_key, supplier_key,
                                json.dumps(data), json.dumps(validate(data))))
            db.executemany("""INSERT INTO invoices (document_id, source, method, number_key, supplier_key, data, issues)
                              VALUES (?, ?, ?, ?, ?, ?, ?)""", records)
            status = "review" if any(row[-1] != "[]" for row in records) else "ready"
            db.execute("""UPDATE documents SET status = ?, error = NULL, notes = ?, text = ?, duration_ms = ?, updated = ?
                          WHERE id = ?""", (status, json.dumps(output["notes"]), output["text"], duration, now(), doc_id))
            index_document(db, doc_id)
            if vector is not None:
                db.execute("INSERT OR REPLACE INTO embeddings VALUES (?, ?)", (doc_id, vector))
            event(db, doc_id, "Processing completed", f"{len(records)} invoice records")

    def retry(self, doc_id):
        with self.connect(write=True) as db:
            row = db.execute("SELECT status FROM documents WHERE id = ?", (doc_id,)).fetchone()
            if row is None:
                return 404
            if row["status"] != "failed" or db.execute(
                "SELECT count(*) FROM documents WHERE status IN ('queued','processing')"
            ).fetchone()[0] >= 100:
                return 409
            db.execute("UPDATE documents SET status = 'queued', error = NULL, updated = ? WHERE id = ?", (now(), doc_id))
            event(db, doc_id, "Retry requested")
            return 202

    def edit(self, doc_id, invoice_id, data, version):
        invoice = normalize(data)
        number_key, supplier_key = key_for(invoice) or (None, None)
        with self.connect(write=True) as db:
            row = db.execute("SELECT version, data FROM invoices WHERE id = ? AND document_id = ?",
                             (invoice_id, doc_id)).fetchone()
            if row is None:
                return 404
            if row["version"] != version:
                return 409
            db.execute("""UPDATE invoices SET data = ?, issues = ?, number_key = ?, supplier_key = ?, version = version + 1
                          WHERE id = ?""",
                       (json.dumps(invoice), json.dumps(validate(invoice)), number_key, supplier_key, invoice_id))
            has_issue = db.execute("SELECT 1 FROM invoices WHERE document_id = ? AND issues != '[]' LIMIT 1",
                                   (doc_id,)).fetchone()
            db.execute("UPDATE documents SET status = ?, updated = ? WHERE id = ?",
                       ("review" if has_issue else "ready", now(), doc_id))
            before = json.loads(row["data"])
            changed = [key for key in invoice if invoice[key] != before[key]]
            details = ", ".join(key.replace("_", " ") for key in changed) or "No fields changed"
            event(db, doc_id, "Invoice corrected", f"Record {invoice_id} · {details}")
            index_document(db, doc_id)
        return 200

    def list(self, query, mode, status, offset):
        match = fts_query(query, mode)
        vector_hits = {}
        if query and mode == "semantic" and self.embeddings.available:
            with self.connect() as db:
                vectors = db.execute("SELECT document_id, vector FROM embeddings").fetchall()
            if vectors:
                vector_hits = self.embeddings.search(query, vectors)
        if query and not match and not vector_hits:
            return {"documents": [], "total": 0, "counts": self.counts()}
        parameters = [json.dumps(vector_hits)]
        match_where = "WHERE (d.id IN (SELECT document_id FROM document_search WHERE document_search MATCH ?) OR e.score IS NOT NULL)" if match else ""
        if match:
            parameters.append(match)
        elif vector_hits:
            match_where = "WHERE e.score IS NOT NULL"
        base = f"""
            WITH vector_matches AS (SELECT key AS id, value AS score FROM json_each(?)),
            listed AS (
                SELECT d.id, d.name, d.extension, d.size, d.created, d.updated, d.duration_ms, d.error,
                d.progress_done, d.progress_total,
                CASE WHEN d.status = 'ready' AND (
                    EXISTS (SELECT 1 FROM documents x WHERE x.sha256 = d.sha256 AND x.id != d.id) OR
                    EXISTS (SELECT 1 FROM invoices a JOIN invoices b
                            ON a.number_key = b.number_key AND a.supplier_key = b.supplier_key AND a.id != b.id
                            WHERE a.document_id = d.id)
                ) THEN 'review' ELSE d.status END AS status,
                (SELECT count(*) FROM invoices WHERE document_id = d.id) AS record_count,
                (SELECT coalesce(sum(json_array_length(issues)), 0) FROM invoices WHERE document_id = d.id) AS issue_count,
                json_extract(f.data, '$.number') AS number, json_extract(f.data, '$.supplier') AS supplier,
                json_extract(f.data, '$.total') AS total, json_extract(f.data, '$.currency') AS currency,
                e.score AS search_score
                FROM documents d LEFT JOIN vector_matches e ON e.id = d.id
                LEFT JOIN invoices f ON f.id = (SELECT min(id) FROM invoices WHERE document_id = d.id)
                {match_where}
            )
        """
        where = "WHERE status IN ('queued', 'processing')" if status == "active" else "WHERE status = ?" if status else ""
        parameters += [status] if status and status != "active" else []
        with self.connect() as db:
            count = db.execute(base + f"SELECT count(*) FROM listed {where}", parameters).fetchone()[0]
            rows = db.execute(base + f"SELECT * FROM listed {where} ORDER BY search_score DESC, created DESC, id DESC LIMIT 25 OFFSET ?",
                              (*parameters, offset))
            documents = [dict(row) for row in rows]
        return {"documents": documents, "total": count, "counts": self.counts()}

    def counts(self):
        with self.connect() as db:
            rows = db.execute("""
                SELECT CASE WHEN d.status = 'ready' AND (
                    EXISTS (SELECT 1 FROM documents x WHERE x.sha256 = d.sha256 AND x.id != d.id) OR
                    EXISTS (SELECT 1 FROM invoices a JOIN invoices b
                            ON a.number_key = b.number_key AND a.supplier_key = b.supplier_key AND a.id != b.id
                            WHERE a.document_id = d.id)
                ) THEN 'review' ELSE d.status END AS effective_status, count(*) AS total
                FROM documents d GROUP BY effective_status
            """)
            return {**dict.fromkeys(STATUSES, 0), **{row[0]: row[1] for row in rows}}

    def detail(self, doc_id):
        with self.connect() as db:
            row = db.execute("SELECT * FROM documents WHERE id = ?", (doc_id,)).fetchone()
            if row is None:
                return None
            document = dict(row)
            document["notes"] = json.loads(document["notes"])
            document["text_preview"] = document.pop("text")[:24_000]
            document.pop("sha256")
            others = pairs(db, doc_id)
            duplicate_file = db.execute("SELECT 1 FROM documents WHERE sha256 = ? AND id != ? LIMIT 1",
                                        (row["sha256"], doc_id)).fetchone()
            document["issues"] = [issue("duplicate_file", "Another uploaded document has identical file contents.")] if duplicate_file else []
            document["records"] = []
            for invoice in db.execute("SELECT * FROM invoices WHERE document_id = ? ORDER BY id", (doc_id,)):
                data = json.loads(invoice["data"])
                issues = json.loads(invoice["issues"])
                matches = []
                for other in others:
                    if other["invoice_id"] != invoice["id"]:
                        continue
                    target = json.loads(other["data"])
                    comparisons = []
                    for field in COMPARE_FIELDS:
                        left, right = data[field], target[field]
                        if field in ("subtotal", "tax", "total") and left is not None and right is not None:
                            equal = Decimal(left) == Decimal(right)
                        else:
                            equal = str(left).casefold() == str(right).casefold()
                        if not equal or left is None or right is None:
                            comparisons.append({"field": field, "this": left, "other": right})
                    (left_key, left), (right_key, right) = item_summary(data["line_items"]), item_summary(target["line_items"])
                    if left_key != right_key or left_key is None or left_key[1] is None:
                        comparisons.append({"field": "line_items", "this": left, "other": right})
                    pair = {row["extension"], other["extension"]}
                    kind = "PDF–PDF" if pair == {".pdf"} else "PDF–spreadsheet" if ".pdf" in pair and pair & SPREADSHEETS else "Invoice match"
                    matches.append({"document_id": other["document_id"], "invoice_id": other["match_id"], "name": other["name"],
                                    "kind": kind, "differences": comparisons})
                if matches:
                    issues.append(issue("duplicate_invoice", "The invoice number and supplier also appear in another record.", "number"))
                document["records"].append({"id": invoice["id"], "source": invoice["source"],
                    "method": invoice["method"], "version": invoice["version"], "invoice": data,
                    "issues": issues, "matches": matches})
            document["events"] = [dict(event_row) for event_row in db.execute(
                "SELECT happened_at, action, detail FROM events WHERE document_id = ? ORDER BY id DESC LIMIT 100", (doc_id,))]
            if document["status"] == "ready" and (document["issues"] or any(i["issues"] for i in document["records"])):
                document["status"] = "review"
            return document

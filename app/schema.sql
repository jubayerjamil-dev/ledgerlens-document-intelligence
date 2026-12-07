CREATE TABLE IF NOT EXISTS documents (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    extension TEXT NOT NULL,
    size INTEGER NOT NULL,
    sha256 TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('queued','processing','ready','review','failed')),
    error TEXT,
    notes TEXT NOT NULL DEFAULT '[]',
    created TEXT NOT NULL,
    updated TEXT NOT NULL,
    duration_ms INTEGER,
    text TEXT NOT NULL DEFAULT '',
    progress_done INTEGER,
    progress_total INTEGER
);
CREATE INDEX IF NOT EXISTS documents_status_created ON documents(status, created);
CREATE INDEX IF NOT EXISTS documents_sha256 ON documents(sha256);
CREATE TABLE IF NOT EXISTS invoices (
    id INTEGER PRIMARY KEY,
    document_id TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    source TEXT NOT NULL,
    method TEXT NOT NULL,
    number_key TEXT,
    supplier_key TEXT,
    data TEXT NOT NULL,
    issues TEXT NOT NULL,
    version INTEGER NOT NULL DEFAULT 1
);
CREATE INDEX IF NOT EXISTS invoices_identity ON invoices(number_key, supplier_key);
CREATE INDEX IF NOT EXISTS invoices_document ON invoices(document_id);
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY,
    document_id TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    happened_at TEXT NOT NULL,
    action TEXT NOT NULL,
    detail TEXT
);
CREATE INDEX IF NOT EXISTS events_document ON events(document_id, id);
CREATE TABLE IF NOT EXISTS embeddings (
    document_id TEXT PRIMARY KEY REFERENCES documents(id) ON DELETE CASCADE,
    vector BLOB NOT NULL
);
CREATE VIRTUAL TABLE IF NOT EXISTS document_search USING fts5(
    document_id UNINDEXED, name, content, invoice_fields, concepts,
    tokenize = 'unicode61 remove_diacritics 2'
);

"""Local BGE embeddings. Runtime never downloads a model."""
import logging
import os
from pathlib import Path
from threading import Lock


MODEL = "BAAI/bge-small-en-v1.5"
QUERY_PREFIX = "Represent this sentence for searching relevant passages: "
THRESHOLD = 0.74


class Embeddings:
    def __init__(self, workspace):
        self.cache = Path(os.environ.get("LEDGER_EMBEDDING_CACHE") or Path(workspace) / "models")
        self.lock = Lock()
        self.model = None
        self.available = self.cache.is_dir()

    def _encode(self, texts):
        if not self.available:
            return None
        with self.lock:
            try:
                from fastembed import TextEmbedding

                if self.model is None:
                    self.model = TextEmbedding(model_name=MODEL, cache_dir=str(self.cache), threads=2, local_files_only=True)
                return b"".join(vector.astype("<f4").tobytes() for vector in self.model.embed(texts))
            except Exception:
                logging.warning("Local embedding model could not be used. Related-concept search remains available.")
                self.available = False
                return None

    def document(self, name, records, text):
        invoices = [record["invoice"] for record in records[:10]]
        descriptions = list(dict.fromkeys(
            item["description"] for invoice in invoices for item in invoice["line_items"] if item["description"]
        ))
        summary = " ".join(" ".join(str(value) for value in invoice.values() if value is not None)
                           for invoice in invoices)
        return self._encode([f"{name[:180]}\n{summary[:900]}\n{text[:1000]}", *descriptions[:12]])

    def search(self, query, stored):
        from numpy import dot, frombuffer

        vector = self._encode([QUERY_PREFIX + query])
        if vector is None:
            return {}
        query_vector = frombuffer(vector, dtype="<f4")
        scores = {}
        for row in stored:
            if not row["vector"] or len(row["vector"]) % len(vector):
                continue
            chunks = frombuffer(row["vector"], dtype="<f4").reshape(-1, len(query_vector))
            score = float(dot(chunks, query_vector).max())
            if score >= THRESHOLD:
                scores[row["document_id"]] = round(score, 5)
        return dict(sorted(scores.items(), key=lambda pair: pair[1], reverse=True)[:100])

from hashlib import sha256
from hmac import compare_digest
import os
from pathlib import Path
import re
from uuid import uuid4
from urllib.parse import urlsplit

from flask import Flask, abort, jsonify, request, send_from_directory
from werkzeug.exceptions import HTTPException

from .invoices import ITEM_KEYS, LABELS
from .pipeline import DocumentError, FORMATS, check_signature
from .store import STATUSES, Store


ROOT = Path(__file__).resolve().parents[1]
MAX_FILE = 25 * 1024 * 1024
MAX_FILES = 12
MAX_REQUEST = 65 * 1024 * 1024
ID = re.compile(r"[a-f0-9]{32}")
MESSAGES = {
    400: "The request contains invalid data.",
    403: "This request did not originate from the application.",
    404: "The requested item could not be found.",
    405: "This action is not supported for that endpoint.",
    409: "The record changed or the action is currently unavailable. Refresh and try again.",
    413: "The upload exceeds the file, batch, or request size limit.",
    500: "The app could not complete the request. Try again or check the server logs.",
}


def create_app(data_root=None):
    origin = os.environ.get("LEDGER_PUBLIC_ORIGIN", "").rstrip("/")
    user = os.environ.get("LEDGER_AUTH_USER", "")
    password = os.environ.get("LEDGER_AUTH_PASSWORD", "")
    public = urlsplit(origin)
    if origin and (public.scheme != "https" or not public.hostname or public.username or public.password or public.path or public.query or public.fragment):
        raise ValueError("LEDGER_PUBLIC_ORIGIN must be an HTTPS origin without a path.")
    if origin and (not user or len(password) < 16):
        raise ValueError("Public mode requires a username and a password of at least 16 characters.")
    if bool(user) != bool(password):
        raise ValueError("Set both authentication variables together.")
    app = Flask(__name__, static_folder=None)
    app.config.update(
        MAX_CONTENT_LENGTH=MAX_REQUEST, MAX_FORM_MEMORY_SIZE=256 * 1024, MAX_FORM_PARTS=MAX_FILES,
        TRUSTED_HOSTS=[public.hostname] if origin else ["localhost", "127.0.0.1", "[::1]"],
    )
    store = Store(data_root or os.getenv("LEDGER_DATA_DIR") or ROOT / "workspace")
    app.extensions["ledger_store"] = store
    dist = ROOT / "frontend" / "dist"

    @app.before_request
    def protect():
        # Force Flask to validate Host even for paths that do not use request.host.
        host = request.host
        if user:
            auth = request.authorization
            valid = auth is not None and auth.type == "basic" and auth.username is not None and auth.password is not None
            if not valid or not (compare_digest(auth.username.encode(), user.encode())
                                 & compare_digest(auth.password.encode(), password.encode())):
                return jsonify(error="Authentication is required."), 401, {"WWW-Authenticate": 'Basic realm="LedgerLens", charset="UTF-8"'}
        if request.path.startswith("/api/") and request.method in {"POST", "PATCH"}:
            actual = request.headers.get("Origin")
            expected = origin or f"http://{host}"
            if request.headers.get("X-LedgerLens") != "1" or actual and actual != expected:
                abort(403)
        if request.path.startswith("/api/") and request.headers.get("Sec-Fetch-Site") == "cross-site":
            abort(403)

    @app.after_request
    def headers(response):
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Cross-Origin-Resource-Policy"] = "same-origin"
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        response.headers["Content-Security-Policy"] = (
            "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
            "connect-src 'self'; font-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
        )
        response.headers["Cache-Control"] = "no-store" if not request.path.startswith("/assets/") else "public, max-age=31536000, immutable"
        if origin:
            response.headers["Strict-Transport-Security"] = "max-age=31536000"
        return response

    @app.errorhandler(HTTPException)
    def error(error):
        return jsonify(error=MESSAGES.get(error.code, "The request could not be completed.")), error.code

    @app.get("/")
    def home():
        if not (dist / "index.html").is_file():
            return "Build the dashboard first with npm run build in frontend/.", 503
        return send_from_directory(dist, "index.html")

    @app.get("/assets/<path:name>")
    def assets(name):
        return send_from_directory(dist / "assets", name)

    @app.get("/api/health")
    def health():
        with store.connect() as db:
            db.execute("SELECT id FROM documents LIMIT 1").fetchone()
        return {"status": "ok", "mode": "gemini" if os.environ.get("LEDGER_GEMINI_KEY") and os.environ.get("LEDGER_GEMINI_MODEL") else "local"}

    @app.get("/api/documents")
    def documents():
        query = request.args.get("q", "").strip()
        status = request.args.get("status", "")
        mode = request.args.get("mode", "keyword")
        offset = request.args.get("offset", "0")
        if len(query) > 160 or status and status not in (*STATUSES, "active") or mode not in ("keyword", "semantic"):
            abort(400)
        if not re.fullmatch(r"[0-9]{1,6}", offset):
            abort(400)
        return store.list(query, mode, status, int(offset))

    @app.post("/api/documents")
    def uploads():
        files = request.files.getlist("files")
        if not files or len(files) > MAX_FILES or len(files) != len(list(request.files.items(multi=True))):
            abort(400)
        saved = []
        errors = []
        for file in files:
            original = (file.filename or "").replace("\\", "/").rsplit("/", 1)[-1]
            name = "".join(character for character in original if character.isprintable()).strip()
            extension = Path(name).suffix.lower()
            if not name or len(name) > 180 or extension not in FORMATS:
                errors.append({"name": name[:180] or "Unnamed file", "error": "File type or name is unsupported."})
                continue
            doc_id = uuid4().hex
            path = store.uploads / (doc_id + extension)
            digest = sha256()
            size = 0
            try:
                header = file.stream.read(512)
                check_signature(extension, header)
                with path.open("xb") as output:
                    chunk = header
                    while chunk:
                        size += len(chunk)
                        if size > MAX_FILE:
                            raise DocumentError("The file exceeds 25 MiB.")
                        digest.update(chunk)
                        output.write(chunk)
                        chunk = file.stream.read(128 * 1024)
                saved.append((doc_id, name, extension, size, digest.hexdigest()))
            except DocumentError as error:
                path.unlink(missing_ok=True)
                errors.append({"name": name, "error": str(error)})
            except OSError:
                path.unlink(missing_ok=True)
                errors.append({"name": name, "error": "The server could not store this file."})
        try:
            if saved and not store.save(saved):
                for doc_id, _, ext, _, _ in saved:
                    (store.uploads / (doc_id + ext)).unlink(missing_ok=True)
                return jsonify(error="The processing queue or workspace storage is full."), 429
        except Exception:
            for doc_id, _, ext, _, _ in saved:
                (store.uploads / (doc_id + ext)).unlink(missing_ok=True)
            raise
        return jsonify(accepted=[{"id": item[0], "name": item[1]} for item in saved], rejected=errors), 202 if saved else 422

    def document_id(value):
        if ID.fullmatch(value) is None:
            abort(404)
        return value

    @app.get("/api/documents/<doc_id>")
    def detail(doc_id):
        result = store.detail(document_id(doc_id))
        if result is None:
            abort(404)
        return result

    @app.get("/api/documents/<doc_id>/export")
    def export(doc_id):
        result = store.detail(document_id(doc_id))
        if result is None:
            abort(404)
        body = {
            "document": {key: result[key] for key in ("id", "name", "status", "created", "updated", "duration_ms", "error")},
            "issues": result["issues"],
            "invoices": [{"source": record["source"], "method": record["method"], "version": record["version"],
                          **record["invoice"], "validation": record["issues"],
                          "matches": record["matches"]} for record in result["records"]],
        }
        filename = f"ledgerlens-{result['id'][:12]}.json"
        return jsonify(body), 200, {"Content-Disposition": f'attachment; filename="{filename}"'}

    @app.post("/api/documents/<doc_id>/retry")
    def retry(doc_id):
        outcome = store.retry(document_id(doc_id))
        if outcome != 202:
            abort(outcome)
        return {"status": "queued"}, 202

    @app.patch("/api/documents/<doc_id>/invoices/<int:invoice_id>")
    def correct(doc_id, invoice_id):
        doc_id = document_id(doc_id)
        if request.content_length is None or request.content_length > 100_000:
            abort(413)
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict) or type(payload.get("version")) is not int:
            abort(400)
        invoice = payload.get("invoice")
        if not isinstance(invoice, dict) or set(invoice) != {*LABELS, "line_items"}:
            abort(400)
        if any(invoice[key] is not None and (not isinstance(invoice[key], (str, int, float)) or
                                            isinstance(invoice[key], bool) or len(str(invoice[key])) > 200) for key in LABELS):
            abort(400)
        items = invoice["line_items"]
        if not isinstance(items, list) or len(items) > 200 or any(not isinstance(item, dict) or
                set(item) != set(ITEM_KEYS) or any(value is not None and (not isinstance(value, (str, int, float)) or
                    isinstance(value, bool) or len(str(value)) > 300) for value in item.values()) for item in items):
            abort(400)
        if not 0 < invoice_id < 2**63:
            abort(404)
        outcome = store.edit(doc_id, invoice_id, invoice, payload["version"])
        if outcome != 200:
            abort(outcome)
        return store.detail(doc_id)

    return app

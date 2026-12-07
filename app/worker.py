from contextlib import contextmanager
import logging
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Event, Thread
from time import perf_counter, sleep
import json


PARSER_ENVIRONMENT = {
    "PATH", "SYSTEMROOT", "WINDIR", "SYSTEMDRIVE", "TEMP", "TMP", "TMPDIR", "LANG", "LC_ALL",
    "LEDGER_GEMINI_KEY", "LEDGER_GEMINI_MODEL", "LEDGER_OCR_WORKERS",
}


@contextmanager
def worker_lock(root):
    """Prevent two server processes recovering the same running jobs."""
    path = Path(root) / "worker.lock"
    with path.open("a+b") as handle:
        handle.seek(0)
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


MAX_JOB_SECONDS = 4 * 3600


def read_progress(path):
    try:
        done, total = map(int, path.read_text(encoding="ascii").split())
        return (done, total) if 0 <= done <= total <= 100_000 else None
    except (OSError, ValueError):
        return None


def supervise(process, progress_file, report, stall_limit, poll=0.25):
    """Wait for the parser. Large scans may run long while pages advance; a stalled parser is stopped."""
    started = last_change = perf_counter()
    seen = None

    def observe():
        nonlocal seen, last_change
        current = read_progress(progress_file)
        if current is not None and current != seen:
            seen, last_change = current, perf_counter()
            try:
                report(*current)
            except Exception:
                logging.warning("Could not record document progress", exc_info=True)

    try:
        while process.poll() is None:
            observe()
            now = perf_counter()
            if now - last_change > stall_limit or now - started > max(stall_limit, MAX_JOB_SECONDS):
                raise subprocess.TimeoutExpired(process.args, stall_limit)
            sleep(poll)
        observe()
        return process.returncode
    finally:
        if process.poll() is None:
            process.kill()
            process.wait()


def run_one(store, job, timeout):
    started = perf_counter()
    try:
        with TemporaryDirectory(dir=store.root) as temporary:
            path = store.uploads / (job["id"] + job["extension"])
            result = Path(temporary) / "result.json"
            progress = Path(temporary) / "progress"
            process = subprocess.Popen(
                [sys.executable, "-m", "app.pipeline", str(path), str(result), str(progress)],
                cwd=Path(__file__).resolve().parents[1],
                env={key: value for key, value in os.environ.items() if key.upper() in PARSER_ENVIRONMENT},
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
            if supervise(process, progress, lambda done, total: store.progress(job["id"], done, total), timeout):
                raise RuntimeError("Document worker exited unexpectedly")
            output = json.loads(result.read_text(encoding="utf-8"))
    except subprocess.TimeoutExpired:
        output = {"error": "Processing stopped making progress within the time limit. Split the file or raise LEDGER_JOB_TIMEOUT."}
    except (OSError, ValueError, RuntimeError):
        output = {"error": "The document worker could not complete this file. Check the file or try again."}
    store.finish(job["id"], output, round((perf_counter() - started) * 1000))


class Worker:
    def __init__(self, store, timeout=900):
        self.store = store
        self.timeout = timeout
        self.stop = Event()
        self.thread = Thread(target=self.run, name="document-queue", daemon=True)

    def run(self):
        while not self.stop.is_set():
            try:
                job = self.store.claim()
                if job:
                    run_one(self.store, job, self.timeout)
                else:
                    self.stop.wait(0.3)
            except Exception:
                logging.exception("Document queue operation failed")
                self.stop.wait(2)

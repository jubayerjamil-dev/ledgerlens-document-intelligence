from contextlib import contextmanager
import logging
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Event, Thread
from time import perf_counter
import json


PARSER_ENVIRONMENT = {
    "PATH", "SYSTEMROOT", "WINDIR", "SYSTEMDRIVE", "TEMP", "TMP", "TMPDIR", "LANG", "LC_ALL",
    "LEDGER_GEMINI_KEY", "LEDGER_GEMINI_MODEL",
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


def run_one(store, job, timeout):
    started = perf_counter()
    try:
        with TemporaryDirectory(dir=store.root) as temporary:
            path = store.uploads / (job["id"] + job["extension"])
            result = Path(temporary) / "result.json"
            execution = subprocess.run(
                [sys.executable, "-m", "app.pipeline", str(path), str(result)],
                cwd=Path(__file__).resolve().parents[1],
                env={key: value for key, value in os.environ.items() if key.upper() in PARSER_ENVIRONMENT},
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                timeout=timeout, check=False,
            )
            if execution.returncode:
                raise RuntimeError("Document worker exited unexpectedly")
            output = json.loads(result.read_text(encoding="utf-8"))
    except subprocess.TimeoutExpired:
        output = {"error": "Processing exceeded the time limit. Try a smaller batch or split the source file."}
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

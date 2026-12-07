import argparse
import os

from dotenv import load_dotenv
from waitress import serve

from .server import MAX_REQUEST, ROOT, create_app
from .worker import Worker, worker_lock


def main():
    load_dotenv(ROOT / ".env")
    cli = argparse.ArgumentParser(description="Start the LedgerLens document workspace.")
    cli.add_argument("--port", type=int, default=8000)
    args = cli.parse_args()
    app = create_app()
    store = app.extensions["ledger_store"]
    deadline = int(os.environ.get("LEDGER_JOB_TIMEOUT", "900"))
    if not 5 <= deadline <= 3600:
        cli.error("LEDGER_JOB_TIMEOUT must be between 5 and 3600 seconds.")
    with worker_lock(store.root):
        store.recover()
        worker = Worker(store, deadline)
        worker.thread.start()
        print(f"LedgerLens is listening on 127.0.0.1:{args.port}", flush=True)
        serve(app, host="127.0.0.1", port=args.port, threads=6, channel_timeout=45,
              connection_limit=40, max_request_body_size=MAX_REQUEST)


if __name__ == "__main__":
    main()

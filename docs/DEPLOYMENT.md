# Private cloud demo

The app serves one workspace and is suitable for an authenticated assessment demo. Use a Linux host that can run Python 3.12 and a persistent worker. Use the local walkthrough if a live URL is unnecessary.

1. Build the React app with `npm ci && npm run build` under `frontend/`. Install `requirements.txt` in a Python 3.12 virtual environment. OpenCV on minimal Linux installs may require system libraries such as `libgl1`.
2. Create an app-specific unprivileged service account and a writable private data directory. Install the application in a read-only directory for that account. Keep `LEDGER_DATA_DIR` on a persistent volume and out of static routes.
3. Use a protected environment file for `LEDGER_PUBLIC_ORIGIN` (the external HTTPS origin), `LEDGER_AUTH_USER`, and `LEDGER_AUTH_PASSWORD` (at least 16 characters). Keep Gemini off unless you intend to send document text to the provider.
4. Run one service instance using `/path/to/.venv/bin/python -m app --port 8000` and set the working directory to the project root. Configure a restart policy and OS-level CPU/memory limits for the service, including its parser processes. Use one instance per data directory.
5. Configure an HTTPS reverse proxy for the same public origin. Forward the original Host header to `127.0.0.1:8000`. Apply connection and request rate limits, enforce the body cap, and keep the backend port private.
6. Verify authentication, upload, status updates, corrections and logs using synthetic data. Restrict server and backup access, and agree on retention before accepting real files.

A Caddy host rule can proxy the service as follows. Use your actual demo domain.

```caddyfile
demo.example.com {
    request_body {
        max_size 65MiB
    }
    reverse_proxy 127.0.0.1:8000
}
```

For optional embedding search, predownload the model using `python -m scripts.prepare_model --cache /path/to/cache` and configure `LEDGER_EMBEDDING_CACHE` to the same location. Mount the model cache read-only for the serving account when possible.

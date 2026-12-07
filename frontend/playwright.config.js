import { defineConfig } from '@playwright/test';
import { existsSync } from 'node:fs';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';

const root = fileURLToPath(new URL('..', import.meta.url));
const windows = process.platform === 'win32';
const localPython = join(root, '.venv', windows ? 'Scripts/python.exe' : 'bin/python');
const localChrome = 'C:/Program Files/Google/Chrome/Application/chrome.exe';
const executablePath = process.env.PLAYWRIGHT_CHROME || (windows && existsSync(localChrome) ? localChrome : undefined);
const python = process.env.LEDGER_PYTHON || (existsSync(localPython) ? localPython : 'python');

export default defineConfig({
  testDir: './e2e',
  timeout: 40_000,
  workers: 1,
  use: { baseURL: 'http://127.0.0.1:8019', launchOptions: { executablePath } },
  webServer: {
    command: `"${python}" -m app --port 8019`,
    cwd: root,
    port: 8019,
    env: {
      LEDGER_DATA_DIR: join(root, 'workspace', process.env.LEDGER_RECORD === '1' ? `walkthrough-run-${Date.now()}` : 'browser-tests'),
      LEDGER_JOB_TIMEOUT: '40',
      LEDGER_EMBEDDING_CACHE: join(root, 'workspace', 'models'),
      LEDGER_GEMINI_KEY: '',
      LEDGER_GEMINI_MODEL: '',
    },
    reuseExistingServer: false,
  },
});

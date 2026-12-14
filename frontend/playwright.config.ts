import { defineConfig } from '@playwright/test'
import { existsSync, mkdirSync } from 'node:fs'
import { randomUUID } from 'node:crypto'
import { resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

const root = fileURLToPath(new URL('..', import.meta.url))
const demoDirectory = resolve(root, 'frontend/.demo')
mkdirSync(demoDirectory, { recursive: true })
const interpreter = resolve(root, process.platform === 'win32' ? '.venv/Scripts/python.exe' : '.venv/bin/python')
const python = process.env.IAAGP_TEST_PYTHON ?? (existsSync(interpreter) ? interpreter : 'python')

export default defineConfig({
  testDir: './tests',
  workers: 1,
  timeout: 80_000,
  use: {
    baseURL: 'http://127.0.0.1:18519',
    channel: 'chrome',
    viewport: { width: 1440, height: 900 },
    trace: 'retain-on-failure',
    video: { mode: 'retain-on-failure', size: { width: 1440, height: 900 } },
  },
  webServer: [
    { command: '"' + python + '" -m iaagp_api --port 18401', cwd: root,
      url: 'http://127.0.0.1:18401/api/health',
      env: { IAAGP_DB: resolve(demoDirectory, 'test-' + randomUUID() + '.db') },
      reuseExistingServer: false },
    { command: 'npm run dev -- --port 18519 --configLoader runner', url: 'http://127.0.0.1:18519',
      env: { IAAGP_TEST_API_PORT: '18401' }, reuseExistingServer: false },
  ],
})

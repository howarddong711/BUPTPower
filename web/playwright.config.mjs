import { defineConfig } from '@playwright/test'
import { randomUUID } from 'node:crypto'
process.env.BP_TEST_DB ||= '.cache/e2e-' + randomUUID()
export default defineConfig({
  testDir: './tests',
  testMatch: /.*\.spec\.mjs/,
  workers: 1,
  timeout: 30000,
  use: { baseURL: 'http://127.0.0.1:18765', channel: 'chromium' },
  webServer: [
    {
      command: 'python -m buptpower serve --port 18767',
      cwd: '..',
      url: 'http://127.0.0.1:18767/api/health',
      env: {
        BP_MODE: 'local',
        BP_ORIGIN: 'http://127.0.0.1:18767',
        BP_DATA: process.env.BP_TEST_DB + '-guest',
        BP_SMTP_HOST: '',
        BP_SMTP_FROM: '',
      },
      reuseExistingServer: false,
    },
    {
      command: 'python -m buptpower serve --port 18765',
      cwd: '..',
      url: 'http://127.0.0.1:18765/api/health',
      env: { BP_MODE: 'demo', BP_ORIGIN: 'http://127.0.0.1:18765', BP_DATA: '.cache/e2e-demo' },
      reuseExistingServer: false,
    },
    {
      command: 'python -m tests.test_webserver',
      cwd: '..',
      url: 'http://127.0.0.1:18766/api/health',
      env: { BP_MODE: 'local', BP_ORIGIN: 'http://127.0.0.1:18766', BP_DATA: process.env.BP_TEST_DB },
      reuseExistingServer: false,
    },
  ],
})

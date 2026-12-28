import { defineConfig, devices } from '@playwright/test'

/** The five screens from the brief. The main journey runs on the first. */
export const SCREENS = [
  { name: 'ipad-mini', width: 744, height: 1133 },
  { name: 'ipad-air', width: 820, height: 1180 },
  { name: 'ipad-pro-11', width: 834, height: 1210 },
  { name: 'ipad-pro-13', width: 1032, height: 1376 },
  { name: 'iphone', width: 390, height: 844 },
]
const tablet = { viewport: { width: 820, height: 1180 }, hasTouch: true, deviceScaleFactor: 2 }
// Set PLAYWRIGHT_CHROMIUM to use a browser that is already installed.
const launchOptions = process.env.PLAYWRIGHT_CHROMIUM ? { executablePath: process.env.PLAYWRIGHT_CHROMIUM } : {}
const python = process.env.PYTHON || 'python'

export default defineConfig({
  testDir: 'e2e',
  timeout: 90_000,
  expect: { timeout: 15_000 },
  workers: 1,
  retries: process.env.CI ? 1 : 0,
  reporter: [['list']],
  use: { baseURL: 'http://localhost:5173', trace: 'retain-on-failure', screenshot: 'only-on-failure' },
  projects: [
    { name: 'chromium', use: { ...devices['Desktop Chrome'], ...tablet, launchOptions } },
    // WebKit's service worker support in Playwright is partial, so the offline test runs in Chromium.
    { name: 'webkit', use: { ...devices['Desktop Safari'], ...tablet }, grepInvert: /@chromium/ },
  ],
  webServer: [
    {
      command: `${python} manage.py migrate --noinput && ${python} -m tests.e2e_server 8000`,
      cwd: '../backend',
      url: 'http://localhost:8000/healthz',
      timeout: 90_000,
      reuseExistingServer: !process.env.CI,
      env: {
        DEBUG: 'true',
        DATABASE_URL: process.env.E2E_DATABASE_URL || 'postgres://folio:folio@localhost:5432/folio_e2e',
        ALLOWED_EMAILS: Array.from({ length: 40 }, (_, i) => `reader${i}@example.com`).join(','),
        SIGNUP_OPEN: 'true',
        LOCAL_STORAGE_DIR: '/tmp/folio-e2e-files',
        ASK_PER_HOUR: '1000',
      },
    },
    { command: 'npm run build && npm run preview', url: 'http://localhost:5173', timeout: 180_000, reuseExistingServer: !process.env.CI },
  ],
})

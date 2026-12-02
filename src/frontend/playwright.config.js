import { defineConfig, devices } from '@playwright/test'

// End-to-end tests (e2e/*.e2e.js) against the running stack in mock mode: nginx serves the
// built app and proxies /api to the real api-service, so every flow goes browser -> nginx ->
// FastAPI -> Postgres/processor/recall-service. Start the stack first (`make run`, or the CI
// e2e job), then `npx playwright test`. E2E_BASE_URL points elsewhere (default: the compose
// frontend on localhost:3000).
export default defineConfig({
  testDir: './e2e',
  testMatch: '**/*.e2e.js', // not *.spec/*.test, so Vitest never picks these up
  outputDir: 'e2e-results/artifacts',
  // The flows write to one shared database (sessions, uploads), so run them one at a time.
  workers: 1,
  fullyParallel: false,
  forbidOnly: !!process.env.CI,
  retries: process.env.CI ? 1 : 0,
  timeout: 120_000, // an upload waits for the processor
  expect: { timeout: 15_000 },
  reporter: [
    ['list'],
    ['html', { outputFolder: 'e2e-results/report', open: 'never' }],
    ['junit', { outputFile: 'e2e-results/junit.xml' }],
  ],
  use: {
    baseURL: process.env.E2E_BASE_URL || 'http://localhost:3000',
    trace: 'retain-on-failure',
    // axe would otherwise measure cards mid fade-in and report contrast that users never see
    reducedMotion: 'reduce',
    screenshot: 'only-on-failure',
  },
  // Desktop and a phone, both Chromium so CI installs one browser.
  projects: [
    { name: 'desktop-chrome', use: { ...devices['Desktop Chrome'] } },
    { name: 'phone', use: { ...devices['Pixel 7'] } },
  ],
})

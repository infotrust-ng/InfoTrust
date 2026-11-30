import { existsSync } from 'node:fs'
import { defineConfig, devices } from '@playwright/test'

const port = Number(process.env.E2E_PORT || 4317)
const bravePath = process.env.BRAVE_PATH || ['/usr/bin/brave-browser', '/snap/bin/brave', '/Applications/Brave Browser.app/Contents/MacOS/Brave Browser'].find((p) => existsSync(p))
const chromePath = process.env.CHROME_PATH

export default defineConfig({
  testDir: './e2e',
  // One shared host whose "deployment" is switched by tests, so run serially.
  workers: 1,
  fullyParallel: false,
  retries: process.env.CI ? 1 : 0,
  timeout: 60_000,
  reporter: process.env.CI ? [['list'], ['html', { open: 'never' }]] : 'list',
  globalSetup: './e2e/support/global-setup.ts',
  use: {
    baseURL: `http://127.0.0.1:${port}`,
    serviceWorkers: 'allow',
    trace: 'retain-on-failure',
  },
  webServer: {
    command: 'node e2e/support/server.mjs',
    url: `http://127.0.0.1:${port}/__e2e/state`,
    reuseExistingServer: false,
    env: { E2E_PORT: String(port) },
  },
  projects: [
    { name: 'chromium', use: { ...devices['Desktop Chrome'] } },
    ...(chromePath ? [{ name: 'chrome', use: { ...devices['Desktop Chrome'], launchOptions: { executablePath: chromePath } } }] : []),
    ...(bravePath ? [{ name: 'brave', use: { ...devices['Desktop Chrome'], launchOptions: { executablePath: bravePath } } }] : []),
    // Mobile profiles emulate viewport, touch and user agent on the Chromium engine.
    { name: 'mobile-android', use: { ...devices['Pixel 7'], ...(chromePath ? { launchOptions: { executablePath: chromePath } } : {}) } },
    { name: 'mobile-ios-viewport', use: { ...devices['iPhone 15'], browserName: 'chromium', ...(chromePath ? { launchOptions: { executablePath: chromePath } } : {}) } },
  ],
})

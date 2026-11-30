import { defineConfig } from '@playwright/test'

// Offline checks run against the PRODUCTION build (the service worker only registers there).
// The API is a stateful fake inside the tests; see e2e-offline/fakeServer.ts. The real server's
// sync rules are covered by the backend suite.
export default defineConfig({
  testDir: './e2e-offline',
  reporter: [['list']],
  workers: 1,
  use: {
    baseURL: 'http://localhost:4173',
    launchOptions: { executablePath: process.env.PLAYWRIGHT_CHROME_PATH || undefined },
  },
  projects: [
    { name: 'phone-360', use: { browserName: 'chromium', viewport: { width: 360, height: 740 } } },
    {
      name: 'desktop-1280',
      use: { browserName: 'chromium', viewport: { width: 1280, height: 800 } },
    },
  ],
  webServer: {
    command: 'npm run build && npx vite preview --port 4173 --strictPort',
    url: 'http://localhost:4173',
    reuseExistingServer: true,
    timeout: 180_000,
  },
})

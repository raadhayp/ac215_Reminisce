import { defineConfig } from 'vitest/config'
import react from '@vitejs/plugin-react'

// Unit tests (Vitest + Testing Library) in a simulated browser (jsdom), with fetch mocked.
// Only src/**/*.test.*: the Playwright tests in e2e/ are named *.e2e.js and run against the
// real stack instead. CI adds the JUnit reporter on the command line (.github/workflows/ci.yml).
export default defineConfig({
  plugins: [react()],
  test: {
    environment: 'jsdom',
    setupFiles: ['./src/test/setup.js'],
    include: ['src/**/*.test.{js,jsx}'],
    restoreMocks: true,
    coverage: {
      provider: 'v8',
      include: ['src/**/*.{js,jsx}'],
      exclude: ['src/**/*.test.{js,jsx}', 'src/main.jsx', 'src/test/**'],
      reporter: ['text', 'cobertura'],
      // The same 80% line gate as every Python suite in CI.
      thresholds: { lines: 80 },
    },
  },
})

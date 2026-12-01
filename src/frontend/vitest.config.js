import { defineConfig } from 'vitest/config'
import react from '@vitejs/plugin-react'

// Unit tests: components and tabs rendered in jsdom with fetch mocked (no API needed).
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
      exclude: ['src/main.jsx', 'src/test/**', 'src/**/*.test.{js,jsx}'],
      reporter: ['text', 'json-summary'],
    },
  },
})

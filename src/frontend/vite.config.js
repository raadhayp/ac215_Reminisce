import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// In Docker, nginx serves the build and proxies /api to the api-service.
// For `npm run dev`, Vite does the same proxying; point it elsewhere with API_PROXY_TARGET.
export default defineConfig({
  plugins: [react()],
  server: {
    proxy: {
      '/api': {
        target: process.env.API_PROXY_TARGET || 'http://localhost:8000',
        rewrite: (path) => path.replace(/^\/api/, ''),
      },
    },
  },
})

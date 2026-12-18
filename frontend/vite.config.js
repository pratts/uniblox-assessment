import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// Proxying /api keeps the browser on one origin, so the backend needs no CORS.
export default defineConfig({
  plugins: [react()],
  server: {
    host: '127.0.0.1',
    port: 5173,
    proxy: { '/api': 'http://127.0.0.1:8000' },
  },
  preview: { host: '127.0.0.1', port: 5173 },
  test: { environment: 'jsdom', setupFiles: './src/test-setup.js' },
})

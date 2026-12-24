import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import tailwind from '@tailwindcss/vite'

const proxy = { '/api': 'http://127.0.0.1:' + (process.env.IAAGP_TEST_API_PORT ?? '8000') }

export default defineConfig(({ mode }) => ({
  plugins: [react(), tailwind()],
  server: { host: '127.0.0.1', port: 5193, strictPort: true, proxy: mode === 'demo' ? undefined : proxy },
  build: { rollupOptions: { output: { manualChunks: { charts: ['recharts'], motion: ['motion/react'] } } } },
  preview: { host: '127.0.0.1', proxy: mode === 'demo' ? undefined : proxy },
}))

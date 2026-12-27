import { defineConfig } from 'vite'

export default defineConfig({
  resolve: { dedupe: ['react', 'react-dom', 'react-is'] },
  server: {
    proxy: { '/api': process.env.BIZVOICE_BACKEND_URL || 'http://127.0.0.1:8000' },
  },
})

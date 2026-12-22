import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'

// https://vite.dev/config/
export default defineConfig({
  plugins: [
    react(),
    tailwindcss(),
  ],
  // No dev proxies: chart history goes through the backend
  // /api/market/kline proxy in dev and production alike (the old
  // /bybit-api Vite proxy masked a production-only page crash).
  optimizeDeps: {
    force: true,
    include: ['@sumsub/websdk']
  }
})

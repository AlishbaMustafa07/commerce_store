import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: { proxy: { '/api': process.env.VITE_API_TARGET || 'http://localhost:8000' } }, // VITE_API_TARGET lets a second dev server talk to another backend
  test: { environment: 'jsdom', globals: true },
})

import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

export default defineConfig({
  plugins: [react()],
  // pdf.js (~500 kB) is loaded on demand only, so a larger chunk there is expected.
  build: {
    chunkSizeWarningLimit: 600,
    rollupOptions: {
      output: {
        // Keep big libraries in their own cached files so app updates do not re-download them.
        manualChunks(id) {
          if (!id.includes('node_modules')) return undefined
          if (id.includes('pdfjs-dist')) return 'pdfjs'
          if (id.includes('@supabase')) return 'supabase'
          if (id.includes('react-router') || id.includes('/react-dom/') || id.includes('/react/') || id.includes('/scheduler/')) return 'react'
          if (id.includes('lucide-react')) return 'icons'
          return 'vendor'
        },
      },
    },
  },
})

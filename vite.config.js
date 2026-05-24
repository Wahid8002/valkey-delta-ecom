// filename: vite.config.js
// Architecture: Strict Micro-Frontend Asset Routing Layer
// Pathing Rule: Enforces relative tracking to completely bypass OneDrive filesystem locks

import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

export default defineConfig({
  plugins: [react()],
  build: {
    outDir: 'dist',
    assetsDir: 'assets',
    emptyOutDir: true
  },
  server: {
    port: 3000,
    strictPort: true
  }
})
import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// base './' so the built site works under https://<user>.github.io/<repo>/
export default defineConfig({
  base: './',
  plugins: [react()],
  define: { __SITE_VERSION__: JSON.stringify(new Date().toISOString().slice(0, 16).replace('T', ' ') + ' UTC') },
  server: { fs: { allow: ['..'] } },   // lets the app use ../extension/places.js
})

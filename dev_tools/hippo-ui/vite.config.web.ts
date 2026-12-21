import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import path from 'path'
import { resolveHippoUrl } from './hippo.config'

// Publish the configured endpoint to the client as import.meta.env.VITE_HIPPO_BASE_URL.
// Vite only injects env vars (not `define` values) into dev-served modules, so this is the
// one mechanism that works for both `vite dev` and `vite build`.
process.env.VITE_HIPPO_BASE_URL = resolveHippoUrl()

/** Web-only build — no Electron plugins. Used for Docker / hosted deployment. */
export default defineConfig({
  plugins: [react()],
  resolve: {
    alias: {
      '@': path.resolve(__dirname, './src'),
    },
  },
  server: {
    host: '0.0.0.0',
    port: 5273,
  },
})

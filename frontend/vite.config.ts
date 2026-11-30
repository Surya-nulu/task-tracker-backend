import { fileURLToPath, URL } from 'node:url'

import { defineConfig, loadEnv } from 'vite'
import vue from '@vitejs/plugin-vue'
import vueDevTools from 'vite-plugin-vue-devtools'

// https://vite.dev/config/
export default defineConfig(({ mode }) => {
  // '' = load every variable, not only VITE_*. API_PROXY_TARGET is read here, in Node,
  // and never reaches browser code.
  const env = loadEnv(mode, process.cwd(), '')
  // 127.0.0.1, not localhost: uvicorn listens on IPv4 only, and Node may resolve
  // localhost to ::1 first.
  const apiTarget = env.API_PROXY_TARGET || 'http://127.0.0.1:8000'

  return {
    plugins: [vue(), vueDevTools()],
    resolve: {
      alias: {
        '@': fileURLToPath(new URL('./src', import.meta.url)),
      },
    },
    server: {
      port: 5173,
      // Fail instead of silently moving to 5174, which CORS_ORIGINS doesn't list.
      strictPort: true,
      // Same shape as nginx in Phase 16: the browser calls its own origin, Vite forwards.
      proxy: {
        '/api': { target: apiTarget },
        '/ws': { target: apiTarget.replace(/^http/, 'ws'), ws: true },
      },
    },
  }
})
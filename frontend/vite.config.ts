import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { VitePWA } from 'vite-plugin-pwa'
import { loadEnv } from 'vite'
import { defineConfig } from 'vitest/config'
import vercel from './vercel.json' with { type: 'json' }

// The preview server sends the live security headers, so the browser tests run under them.
const headers = Object.fromEntries(vercel.headers[0].headers.map(({ key, value }) => [key, value]))

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), '')
  const name = env.VITE_APP_NAME || 'Folio'
  const api = env.API_URL || 'http://localhost:8000'
  const proxy = Object.fromEntries(['/api', '/accounts'].map((path) => [path, { target: api, changeOrigin: false }]))
  return {
    plugins: [
      react(),
      tailwindcss(),
      { name: 'app-name', transformIndexHtml: (html: string) => html.replaceAll('%APP_NAME%', name) },
      VitePWA({
        strategies: 'injectManifest',
        srcDir: 'src',
        filename: 'sw.ts',
        registerType: 'prompt',
        injectRegister: false,
        injectManifest: {
          // Latin fonts and the app itself. Everything else is kept when first used.
          globPatterns: ['index.html', 'assets/*.{js,css,mjs}', 'assets/*-latin-*.woff2', '*.{svg,png}'],
          globIgnores: ['**/*-latin-ext-*', '**/*vietnamese*'],
          maximumFileSizeToCacheInBytes: 4_000_000,
        },
        manifest: {
          name,
          short_name: name,
          description: 'A private reading app',
          start_url: '/',
          display: 'standalone',
          background_color: '#f7f3ea',
          theme_color: '#f7f3ea',
          icons: [
            { src: '/icon-192.png', sizes: '192x192', type: 'image/png' },
            { src: '/icon-512.png', sizes: '512x512', type: 'image/png' },
            { src: '/icon-512.png', sizes: '512x512', type: 'image/png', purpose: 'maskable' },
          ],
        },
      }),
    ],
    server: { port: 5173, strictPort: true, proxy },
    preview: { port: 5173, strictPort: true, proxy, headers },
    build: { target: 'safari17', chunkSizeWarningLimit: 900 },
    test: { environment: 'jsdom', setupFiles: ['src/test-setup.ts'], include: ['src/**/*.test.{ts,tsx}'] },
  }
})

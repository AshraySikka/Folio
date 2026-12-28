import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter } from 'react-router'
import { MutationCache, QueryCache, QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { App } from './App'
import './fonts'
import { ApiError, OfflineError } from './lib/api'
import './styles/index.css'

/** A 403 without a reason code means the session has ended. */
function onError(error: unknown): void {
  if (error instanceof ApiError && error.status === 403 && error.code === 'not_authenticated') void client.invalidateQueries({ queryKey: ['session'] })
}

const client = new QueryClient({
  queryCache: new QueryCache({ onError }),
  mutationCache: new MutationCache({ onError }),
  defaultOptions: {
    queries: {
      staleTime: 15_000,
      // Requests run offline too, so that saved copies can answer.
      networkMode: 'always',
      retry: (count, error) => (error instanceof OfflineError ? navigator.onLine && count < 4 : false),
      retryDelay: (count) => Math.min(1500 * 2 ** count, 15_000),
    },
    mutations: { networkMode: 'always' },
  },
})

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <QueryClientProvider client={client}>
      <BrowserRouter>
        <App />
      </BrowserRouter>
    </QueryClientProvider>
  </StrictMode>,
)

if ('serviceWorker' in navigator && import.meta.env.PROD) {
  void navigator.serviceWorker.register('/sw.js').then((registration) => {
    registration.addEventListener('updatefound', () => {
      const worker = registration.installing
      worker?.addEventListener('statechange', () => {
        // Take a new version only when nobody is reading. It applies on the next visit.
        if (worker.state === 'installed' && navigator.serviceWorker.controller && !location.pathname.startsWith('/read/')) worker.postMessage({ type: 'SKIP_WAITING' })
      })
    })
  })
}

/// <reference lib="webworker" />
import { CacheableResponsePlugin } from 'workbox-cacheable-response'
import { ExpirationPlugin } from 'workbox-expiration'
import { cleanupOutdatedCaches, createHandlerBoundToURL, precacheAndRoute } from 'workbox-precaching'
import { NavigationRoute, registerRoute } from 'workbox-routing'
import { CacheFirst } from 'workbox-strategies'

declare const self: ServiceWorkerGlobalScope & { __WB_MANIFEST: Array<{ url: string; revision: string | null }> }

precacheAndRoute(self.__WB_MANIFEST)
cleanupOutdatedCaches()

// Signing in with Google is a full page visit to these paths, so they must reach the server.
registerRoute(new NavigationRoute(createHandlerBoundToURL('/index.html'), { denylist: [/^\/api\//, /^\/accounts\//] }))

const ok = new CacheableResponsePlugin({ statuses: [200] })
// Covers and figures never change at one address, so the saved copy is always right.
registerRoute(
  ({ url }) => /^\/api\/books\/[^/]+\/(cover|figures\/)/.test(url.pathname),
  new CacheFirst({ cacheName: 'pictures', plugins: [ok, new ExpirationPlugin({ maxEntries: 3000 })] }),
)
registerRoute(({ url }) => url.pathname.startsWith('/dict/'), new CacheFirst({ cacheName: 'dictionary', plugins: [ok] }))
registerRoute(
  ({ url }) => url.pathname.startsWith('/assets/') || url.pathname.startsWith('/pdf/'),
  new CacheFirst({ cacheName: 'extras', plugins: [ok, new ExpirationPlugin({ maxEntries: 400 })] }),
)

self.addEventListener('message', (event) => {
  if (event.data?.type === 'SKIP_WAITING') void self.skipWaiting()
})

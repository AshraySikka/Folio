import { lazy, Suspense, useEffect, useLayoutEffect } from 'react'
import { Navigate, Route, Routes, useLocation } from 'react-router'
import { useQueryClient } from '@tanstack/react-query'
import { Notice, Toasts, Waiting } from './components/ui'
import { ResetPassword, VerifyEmail } from './features/auth/EmailLinks'
import { Login } from './features/auth/Login'
import Library from './features/library/Library'
import { errorText } from './lib/api'
import { applyTheme, usePreferences } from './lib/preferences'
import { useSession } from './lib/session'
import { startSync } from './lib/sync'

const Reader = lazy(() => import('./features/reader/Reader'))
const Review = lazy(() => import('./features/review/Review'))
const Kindle = lazy(() => import('./features/kindle/Kindle'))
const Words = lazy(() => import('./features/words/Words'))
const Settings = lazy(() => import('./features/settings/Settings'))

export function App() {
  const theme = usePreferences((p) => p.theme)
  const { data: session, error, refetch } = useSession()
  const signedIn = Boolean(session?.user)
  const { pathname } = useLocation()
  const client = useQueryClient()
  useLayoutEffect(() => applyTheme(theme), [theme])
  useEffect(() => (signedIn ? startSync() : undefined), [signedIn])
  useEffect(() => void window.scrollTo(0, 0), [pathname])
  useEffect(() => {
    // The rest of the app is fetched while idle, so a first visit is enough to read offline.
    if (signedIn) void Promise.all([import('./features/reader/Reader'), import('./features/words/Words')]).catch(() => undefined)
  }, [signedIn, client])

  if (error && !session) return <Notice onRetry={() => void refetch()}>{errorText(error)}</Notice>
  if (!session) return <Waiting label="Waking up. This can take a minute after a rest." />
  return (
    <>
      <Suspense fallback={<Waiting />}>
        <Routes>
          <Route path="/reset-password/:key?" element={<ResetPassword />} />
          <Route path="/verify-email/:key" element={<VerifyEmail />} />
          {session.user ? (
            <>
              <Route path="/" element={<Library />} />
              <Route path="/read/:id" element={<Reader />} />
              <Route path="/books/:id/review" element={<Review />} />
              <Route path="/kindle" element={<Kindle />} />
              <Route path="/words" element={<Words />} />
              <Route path="/settings" element={<Settings user={session.user} />} />
              <Route path="*" element={<Navigate to="/" replace />} />
            </>
          ) : (
            <Route path="*" element={<Login session={session} />} />
          )}
        </Routes>
      </Suspense>
      <Toasts />
    </>
  )
}

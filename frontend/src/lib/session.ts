import { useQuery } from '@tanstack/react-query'
import { api, OfflineError } from './api'
import { adoptAccountPreferences } from './preferences'
import type { Session } from './types'

const KEY = 'folio-session'

export function useSession() {
  return useQuery({
    queryKey: ['session'],
    staleTime: 5 * 60_000,
    queryFn: async (): Promise<Session> => {
      try {
        const session = await api<Session>('/api/session')
        localStorage.setItem(KEY, JSON.stringify(session))
        if (session.user) adoptAccountPreferences(session.user.preferences)
        return session
      } catch (error) {
        // Offline, the last known session opens the library. The server still guards everything.
        const saved = localStorage.getItem(KEY)
        if (error instanceof OfflineError && saved) return JSON.parse(saved)
        throw error
      }
    },
  })
}

export function forgetSession(): void {
  localStorage.removeItem(KEY)
}

const AUTH = '/api/_allauth/browser/v1'

/** allauth answers 401 when a step is complete but another remains, such as email verification. */
export async function authenticate(path: 'login' | 'signup', email: string, password: string): Promise<void> {
  await api(`${AUTH}/auth/${path}`, { method: 'POST', body: { email, password } })
}
export const signOut = () => api(`${AUTH}/auth/session`, { method: 'DELETE' }).catch(() => undefined) // 401 means signed out
export const requestReset = (email: string) => api(`${AUTH}/auth/password/request`, { method: 'POST', body: { email } })
/** The `key` here is the 6 digit code from the email. */
export const resetPassword = (key: string, password: string) => api(`${AUTH}/auth/password/reset`, { method: 'POST', body: { key, password } })
export const verifyEmail = (key: string) => api(`${AUTH}/auth/email/verify`, { method: 'POST', body: { key } })
export const resendVerification = () => api(`${AUTH}/auth/email/verify/resend`, { method: 'POST' })
export const changePassword = (current_password: string, new_password: string) =>
  api(`${AUTH}/account/password/change`, { method: 'POST', body: current_password ? { current_password, new_password } : { new_password } })
export const GOOGLE_URL = `${AUTH}/auth/provider/redirect`

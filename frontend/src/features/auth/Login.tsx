import { useState } from 'react'
import { Link, useSearchParams } from 'react-router'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { Button, Field, inputLook } from '../../components/ui'
import { APP_NAME } from '../../config'
import { ApiError, csrfToken, errorText } from '../../lib/api'
import { authenticate, GOOGLE_URL } from '../../lib/session'
import type { Session } from '../../lib/types'
import { VerifyCode } from './VerifyCode'

const GOOGLE_ERRORS: Record<string, string> = {
  signup_closed: 'That Google account is not on the invite list.',
  cancelled: 'Signing in with Google was cancelled.',
}

export function Login({ session }: { session: Session }) {
  const [creating, setCreating] = useState(false)
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [params] = useSearchParams()
  const client = useQueryClient()
  const enter = useMutation({
    mutationFn: () => authenticate(creating ? 'signup' : 'login', email.trim(), password),
    onSuccess: () => client.invalidateQueries({ queryKey: ['session'] }),
  })
  const verify = enter.error instanceof ApiError && enter.error.status === 401
  const failed = params.get('error')
  if (verify) {
    return (
      <main className="mx-auto grid min-h-dvh max-w-sm content-center gap-6 px-6 py-12">
        <h1 className="font-serif text-4xl">{APP_NAME}</h1>
        <VerifyCode email={email.trim()} onBack={() => { setCreating(false); setPassword(''); enter.reset() }} />
      </main>
    )
  }
  return (
    <main className="mx-auto grid min-h-dvh max-w-sm content-center gap-6 px-6 py-12">
      <h1 className="font-serif text-4xl">{APP_NAME}</h1>
      {failed && <p role="alert">{GOOGLE_ERRORS[failed] ?? 'Signing in with Google did not work. Please try again.'}</p>}
      {session.google && (
        <>
          {/* A full page visit, because pop ups fail in apps added to the Home Screen. */}
          <form method="post" action={GOOGLE_URL}>
            <input type="hidden" name="csrfmiddlewaretoken" value={csrfToken()} />
            <input type="hidden" name="provider" value="google" />
            <input type="hidden" name="process" value="login" />
            <input type="hidden" name="callback_url" value={`${window.location.origin}/`} />
            <Button type="submit" kind="line" className="w-full">
              Continue with Google
            </Button>
          </form>
          <p className="text-center text-sm text-soft">or use your email</p>
        </>
      )}
      <form
        className="grid gap-4"
        onSubmit={(event) => {
          event.preventDefault()
          enter.mutate()
        }}
      >
        <Field label="Email">{(id) => <input id={id} type="email" required autoComplete="email" className={inputLook} value={email} onChange={(event) => setEmail(event.target.value)} />}</Field>
        <Field label="Password" hint={creating ? 'At least 10 characters.' : undefined}>
          {(id) => <input id={id} type="password" required minLength={creating ? 10 : undefined} autoComplete={creating ? 'new-password' : 'current-password'} className={inputLook} value={password} onChange={(event) => setPassword(event.target.value)} />}
        </Field>
        {enter.error && <p role="alert">{errorText(enter.error)}</p>}
        <Button type="submit" kind="solid" disabled={enter.isPending}>
          {creating ? 'Create account' : 'Sign in'}
        </Button>
      </form>
      <div className="flex justify-between text-sm">
        <button type="button" className="min-h-11 underline underline-offset-4" onClick={() => { setCreating(!creating); enter.reset() }}>
          {creating ? 'I have an account' : 'Create an account'}
        </button>
        {session.password_reset && !creating && (
          <Link to="/reset-password" className="inline-flex min-h-11 items-center underline underline-offset-4">
            Forgot password
          </Link>
        )}
      </div>
    </main>
  )
}

import { useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router'
import { useMutation } from '@tanstack/react-query'
import { Button, Field, inputLook } from '../../components/ui'
import { ApiError, errorText } from '../../lib/api'
import { requestReset, resetPassword, verifyEmail } from '../../lib/session'

/** allauth replies 401 when the step worked and the reader still has to sign in. */
async function finished(step: Promise<unknown>): Promise<void> {
  await step.catch((error: unknown) => {
    if (!(error instanceof ApiError && error.status === 401)) throw error
  })
}

const layout = 'mx-auto grid min-h-dvh max-w-sm content-center gap-5 px-6'

export function ResetPassword() {
  const { key } = useParams()
  const navigate = useNavigate()
  const [value, setValue] = useState('')
  const act = useMutation({
    mutationFn: () => finished(key ? resetPassword(key, value) : requestReset(value.trim())),
    onSuccess: () => key && navigate('/'),
  })
  return (
    <main className={layout}>
      <h1 className="font-serif text-3xl">{key ? 'Choose a new password' : 'Reset your password'}</h1>
      {act.isSuccess && !key ? (
        <p>If that address has an account, a link is on its way.</p>
      ) : (
        <form className="grid gap-4" onSubmit={(event) => { event.preventDefault(); act.mutate() }}>
          <Field label={key ? 'New password' : 'Email'} hint={key ? 'At least 10 characters.' : undefined}>
            {(id) => <input id={id} type={key ? 'password' : 'email'} autoComplete={key ? 'new-password' : 'email'} minLength={key ? 10 : undefined} required className={inputLook} value={value} onChange={(event) => setValue(event.target.value)} />}
          </Field>
          {act.error && <p role="alert">{errorText(act.error)}</p>}
          <Button type="submit" kind="solid" disabled={act.isPending}>
            {key ? 'Save password' : 'Send link'}
          </Button>
        </form>
      )}
      <Link to="/" className="inline-flex min-h-11 items-center text-sm underline underline-offset-4">
        Back to sign in
      </Link>
    </main>
  )
}

export function VerifyEmail() {
  const { key = '' } = useParams()
  const verify = useMutation({ mutationFn: () => finished(verifyEmail(key)) })
  return (
    <main className={layout}>
      <h1 className="font-serif text-3xl">Confirm your email</h1>
      {verify.isSuccess ? (
        <p>
          Your address is confirmed.{' '}
          <Link to="/" className="underline underline-offset-4">
            Continue
          </Link>
        </p>
      ) : (
        <Button kind="solid" disabled={verify.isPending} onClick={() => verify.mutate()}>
          Confirm
        </Button>
      )}
      {verify.error && <p role="alert">{errorText(verify.error)}</p>}
    </main>
  )
}

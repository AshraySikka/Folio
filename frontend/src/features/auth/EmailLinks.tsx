import { useState } from 'react'
import { Link } from 'react-router'
import { useMutation } from '@tanstack/react-query'
import { Button, Field, inputLook } from '../../components/ui'
import { ApiError, errorText } from '../../lib/api'
import { requestReset, resetPassword } from '../../lib/session'
import { CodeField, codeErrorText } from './CodeField'

/** allauth replies 401 when the step worked and the reader still has to do something. */
async function finished(step: Promise<unknown>): Promise<void> {
  await step.catch((error: unknown) => {
    if (!(error instanceof ApiError && error.status === 401)) throw error
  })
}

export function ResetPassword() {
  const [email, setEmail] = useState('')
  const [code, setCode] = useState('')
  const [password, setPassword] = useState('')
  const send = useMutation({ mutationFn: () => finished(requestReset(email.trim())) })
  const save = useMutation({ mutationFn: () => finished(resetPassword(code, password)) })
  const startAgain = () => { setCode(''); send.reset(); save.reset() }
  return (
    <main className="mx-auto grid min-h-dvh max-w-sm content-center gap-5 px-6">
      <h1 className="font-serif text-3xl">Reset your password</h1>
      {save.isSuccess ? (
        <p role="status">Your password is changed. Sign in with the new one.</p>
      ) : send.isSuccess ? (
        <>
          <p>If {email.trim()} has an account, a code is on its way.</p>
          <form className="grid gap-4" onSubmit={(event) => { event.preventDefault(); save.mutate() }}>
            <CodeField value={code} onChange={setCode} />
            <Field label="New password" hint="At least 10 characters.">
              {(id) => <input id={id} type="password" required minLength={10} autoComplete="new-password" className={inputLook} value={password} onChange={(event) => setPassword(event.target.value)} />}
            </Field>
            {save.error && <p role="alert">{codeErrorText(save.error)}</p>}
            <Button type="submit" kind="solid" disabled={save.isPending}>
              Save password
            </Button>
          </form>
          <button type="button" className="min-h-11 text-left text-sm underline underline-offset-4" onClick={startAgain}>
            Start again
          </button>
        </>
      ) : (
        <form className="grid gap-4" onSubmit={(event) => { event.preventDefault(); send.mutate() }}>
          <Field label="Email">
            {(id) => <input id={id} type="email" autoComplete="email" required className={inputLook} value={email} onChange={(event) => setEmail(event.target.value)} />}
          </Field>
          {send.error && <p role="alert">{errorText(send.error)}</p>}
          <Button type="submit" kind="solid" disabled={send.isPending}>
            Send code
          </Button>
        </form>
      )}
      <Link to="/" className="inline-flex min-h-11 items-center text-sm underline underline-offset-4">
        Back to sign in
      </Link>
    </main>
  )
}

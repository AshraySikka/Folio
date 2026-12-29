import { useState } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { Button } from '../../components/ui'
import { resendVerification, verifyEmail } from '../../lib/session'
import { CodeField, codeErrorText } from './CodeField'

export function VerifyCode({ email, onBack }: { email: string; onBack: () => void }) {
  const [code, setCode] = useState('')
  const client = useQueryClient()
  const verify = useMutation({
    mutationFn: () => verifyEmail(code),
    onSuccess: () => client.invalidateQueries({ queryKey: ['session'] }),
  })
  const resend = useMutation({ mutationFn: resendVerification, onSuccess: () => { setCode(''); verify.reset() } })
  const error = verify.error ?? resend.error
  return (
    <>
      <p>We sent a code to {email}.</p>
      <form className="grid gap-4" onSubmit={(event) => { event.preventDefault(); verify.mutate() }}>
        <CodeField value={code} onChange={setCode} />
        {error && <p role="alert">{codeErrorText(error)}</p>}
        {resend.isSuccess && !error && <p role="status">A new code is on its way.</p>}
        <Button type="submit" kind="solid" disabled={verify.isPending}>
          Confirm
        </Button>
      </form>
      <div className="flex justify-between text-sm">
        <button type="button" className="min-h-11 underline underline-offset-4" onClick={() => resend.mutate()} disabled={resend.isPending}>
          Send a new code
        </button>
        <button type="button" className="min-h-11 underline underline-offset-4" onClick={onBack}>
          Back to sign in
        </button>
      </div>
    </>
  )
}

import { Field, inputLook } from '../../components/ui'
import { ApiError, errorText } from '../../lib/api'

export function CodeField({ value, onChange }: { value: string; onChange: (code: string) => void }) {
  return (
    <Field label="6 digit code" hint="It works for 15 minutes. Look in your spam folder too.">
      {(id) => <input id={id} required inputMode="numeric" autoComplete="one-time-code" pattern="[0-9]{6}" maxLength={6} className={`${inputLook} tracking-[0.3em]`} value={value} onChange={(event) => onChange(event.target.value.replace(/\D/g, ''))} />}
    </Field>
  )
}

/** allauth answers 409 once a code has expired or was entered wrongly too many times. */
export function codeErrorText(error: unknown): string {
  if (error instanceof ApiError && error.status === 429) return 'Please wait a few seconds, then try again.'
  return error instanceof ApiError && error.status === 409 ? 'That code no longer works. Start again to get a new one.' : errorText(error)
}

import { useState } from 'react'
import { Link } from 'react-router'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { Button, Dialog, Field, Icon, inputLook, say, Toggle } from '../../components/ui'
import { api, errorText } from '../../lib/api'
import { forgetEverything } from '../../lib/db'
import { downloadDictionary } from '../../lib/dictionary'
import { setPreferences, usePreferences } from '../../lib/preferences'
import { changePassword, forgetSession, signOut } from '../../lib/session'
import { flush, useSyncStatus } from '../../lib/sync'
import type { User } from '../../lib/types'

export default function Settings({ user }: { user: User }) {
  const client = useQueryClient()
  const { goalOn, goalMinutes } = usePreferences()
  const [words, setWords] = useState<number | null>(null)
  const [dialog, setDialog] = useState<'password' | 'delete' | 'leave' | null>(null)
  const ask = useMutation({
    mutationFn: (ask_enabled: boolean) => api('/api/account', { method: 'PATCH', body: { ask_enabled } }),
    onSuccess: () => client.invalidateQueries({ queryKey: ['session'] }),
  })
  const dictionary = useMutation({
    mutationFn: () => downloadDictionary((done, total) => setWords(done / total)),
    onSuccess: () => say('The dictionary now works offline'),
    onSettled: () => setWords(null),
  })
  const leave = async () => {
    await flush()
    if (useSyncStatus.getState().waiting > 0 && dialog !== 'leave') {
      setDialog('leave')
      return
    }
    await signOut()
    await cleared()
  }
  return (
    <main className="mx-auto max-w-xl px-5 pb-24 pt-[calc(env(safe-area-inset-top)+12px)] sm:px-8">
      <Link to="/" className="-ml-2 inline-flex min-h-11 items-center gap-1 text-soft">
        <Icon name="back" /> Library
      </Link>
      <h1 className="mb-8 mt-4 font-serif text-3xl">Settings</h1>

      <Section title="Ask">
        <Toggle label="Use Ask" hint="Sends passages from your books and your questions to Voyage and Anthropic. Titles and authors are not sent." checked={user.ask_enabled === true} disabled={ask.isPending} onChange={(on) => ask.mutate(on)} />
        {ask.error && <p role="alert">{errorText(ask.error)}</p>}
      </Section>

      <Section title="Reading">
        <Toggle label="Daily goal" checked={goalOn} onChange={(on) => setPreferences({ goalOn: on })} />
        {goalOn && (
          <label className="flex min-h-11 items-center justify-between gap-4 pb-3">
            Minutes a day
            <input type="number" inputMode="numeric" min={5} max={600} className={`${inputLook} w-24`} value={goalMinutes} onChange={(event) => setPreferences({ goalMinutes: Math.max(1, Number(event.target.value)) })} />
          </label>
        )}
        <Row onClick={() => dictionary.mutate()} disabled={dictionary.isPending} note="About 17 MB">
          {words === null ? 'Save the dictionary for offline use' : `Saving ${Math.round(words * 100)}%`}
        </Row>
        {dictionary.error && <p role="alert">{errorText(dictionary.error)}</p>}
      </Section>

      <Section title="Account">
        <p className="py-3">{user.email}</p>
        <Row onClick={() => setDialog('password')}>{user.has_password ? 'Change password' : 'Set a password'}</Row>
        <a href="/api/account/export" download className="flex min-h-12 items-center border-t border-line">
          Export my data
        </a>
        <Row onClick={() => void leave()}>Sign out</Row>
        <Row onClick={() => setDialog('delete')}>Delete my account</Row>
      </Section>

      <p className="mt-10 text-sm leading-relaxed text-soft">Definitions come from WordNet 3.1, copyright Princeton University.</p>

      {dialog === 'password' && <Password user={user} onClose={() => setDialog(null)} />}
      {dialog === 'delete' && <DeleteAccount user={user} onClose={() => setDialog(null)} />}
      {dialog === 'leave' && (
        <Dialog title="Some changes are not saved yet" onClose={() => setDialog(null)}>
          <p className="mb-5 leading-relaxed">Signing out removes them from this device. Connect to the internet first to keep them.</p>
          <div className="flex justify-end gap-2">
            <Button onClick={() => setDialog(null)}>Stay</Button>
            <Button kind="solid" onClick={() => void leave()}>
              Sign out anyway
            </Button>
          </div>
        </Dialog>
      )}
    </main>
  )
}

/** The next person to use this device must not find anything. */
async function cleared(): Promise<void> {
  await forgetEverything()
  forgetSession()
  window.location.assign('/')
}

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="mb-8">
      <h2 className="mb-1 text-sm text-soft">{title}</h2>
      <div className="divide-y divide-line border-y border-line">{children}</div>
    </section>
  )
}

function Row({ note, children, ...rest }: React.ButtonHTMLAttributes<HTMLButtonElement> & { note?: string }) {
  return (
    <button type="button" className="flex min-h-12 w-full items-center justify-between gap-4 text-left disabled:opacity-60" {...rest}>
      {children}
      {note && <span className="text-sm text-soft">{note}</span>}
    </button>
  )
}

function Password({ user, onClose }: { user: User; onClose: () => void }) {
  const client = useQueryClient()
  const [current, setCurrent] = useState('')
  const [next, setNext] = useState('')
  const save = useMutation({
    mutationFn: () => changePassword(current, next),
    onSuccess: () => {
      say('Password saved')
      void client.invalidateQueries({ queryKey: ['session'] })
      onClose()
    },
  })
  return (
    <Dialog title={user.has_password ? 'Change password' : 'Set a password'} onClose={onClose}>
      <form className="grid gap-4" onSubmit={(event) => { event.preventDefault(); save.mutate() }}>
        {user.has_password && <Field label="Current password">{(id) => <input id={id} type="password" required autoComplete="current-password" className={inputLook} value={current} onChange={(event) => setCurrent(event.target.value)} />}</Field>}
        <Field label="New password" hint="At least 10 characters.">{(id) => <input id={id} type="password" required minLength={10} autoComplete="new-password" className={inputLook} value={next} onChange={(event) => setNext(event.target.value)} />}</Field>
        {save.error && <p role="alert">{errorText(save.error)}</p>}
        <Button type="submit" kind="solid" disabled={save.isPending}>
          Save
        </Button>
      </form>
    </Dialog>
  )
}

function DeleteAccount({ user, onClose }: { user: User; onClose: () => void }) {
  const [email, setEmail] = useState('')
  const remove = useMutation({ mutationFn: () => api('/api/account', { method: 'DELETE', body: { email } }), onSuccess: cleared })
  return (
    <Dialog title="Delete my account" onClose={onClose}>
      <p className="mb-4 leading-relaxed">Every book, highlight, note and question is removed for good. Export your data first if you want a copy.</p>
      <form className="grid gap-4" onSubmit={(event) => { event.preventDefault(); remove.mutate() }}>
        <Field label={`Type ${user.email} to confirm`}>{(id) => <input id={id} type="email" autoComplete="off" className={inputLook} value={email} onChange={(event) => setEmail(event.target.value)} />}</Field>
        {remove.error && <p role="alert">{errorText(remove.error)}</p>}
        <div className="flex justify-end gap-2">
          <Button onClick={onClose}>Cancel</Button>
          <Button type="submit" kind="solid" disabled={remove.isPending || email.toLowerCase() !== user.email.toLowerCase()}>
            Delete everything
          </Button>
        </div>
      </form>
    </Dialog>
  )
}

import { useEffect, useRef, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Button, Choices, inputLook, Notice, Panel, Toggle, Waiting } from '../../components/ui'
import { api, ApiError, errorText } from '../../lib/api'
import { editBook } from '../../lib/books'
import { flush } from '../../lib/sync'
import type { AskState, BookDetail, Place, Turn } from '../../lib/types'
import { StorySoFar } from './StorySoFar'

export interface Here {
  place: Place
  ordinal: number
  page?: number
}
interface Props {
  book: BookDetail
  here: Here
  chapterTitle: string
  initial: string
  onJump: (bid: string) => void
  onClose: () => void
}

export function AskPanel(props: Props) {
  const { book, onClose } = props
  const [tab, setTab] = useState<'questions' | 'story'>('questions')
  const url = `/api/books/${book.id}/ask`
  const state = useQuery({
    queryKey: ['ask', book.id],
    queryFn: async () => {
      // The server decides whether to ask for the place again, so it needs the latest page turns.
      await flush()
      return api<AskState>(url)
    },
    refetchOnMount: 'always',
    gcTime: 0,
    refetchInterval: (query) => (query.state.data?.turns.some((turn) => turn.status === 'pending') ? 1200 : false),
  })
  const data = state.data
  return (
    <Panel title="Ask" onClose={onClose}>
      {state.error && !data && <Notice onRetry={() => void state.refetch()}>{errorText(state.error)}</Notice>}
      {!data && !state.error && <Waiting />}
      {data && !data.configured && <p className="py-6">Ask is not set up on this server. Add an Anthropic key to turn it on.</p>}
      {data?.configured && !data.enabled && <Consent onDone={() => void state.refetch()} />}
      {data?.configured && data.enabled && (
        <div className="grid gap-4">
          <Boundary {...props} state={data} />
          {(!data.needs_boundary || !data.guard_on) && (
            <>
              <Choices label="Ask" value={tab} onChange={setTab} options={[{ value: 'questions', label: 'Questions' }, { value: 'story', label: 'Story so far' }]} />
              {tab === 'questions' ? <Questions {...props} state={data} /> : <StorySoFar bookId={book.id} />}
            </>
          )}
        </div>
      )}
    </Panel>
  )
}

function Consent({ onDone }: { onDone: () => void }) {
  const enable = useMutation({ mutationFn: () => api('/api/account', { method: 'PATCH', body: { ask_enabled: true } }), onSuccess: onDone })
  return (
    <div className="grid gap-4 py-2 leading-relaxed">
      <p>Ask answers questions about this book from the pages you have read.</p>
      <p>To do that, passages from the book and your questions are sent to two companies. Voyage, part of MongoDB, makes the search index. Anthropic writes and checks the answers.</p>
      <p>The book's title and author are not sent. Nothing is sent until you turn this on, and you can turn it off in Settings.</p>
      <p>Ask is built to avoid spoilers, but it can make mistakes.</p>
      {enable.error && <p role="alert">{errorText(enable.error)}</p>}
      <Button kind="solid" disabled={enable.isPending} onClick={() => enable.mutate()}>
        Turn on Ask
      </Button>
    </div>
  )
}

// Where the reader is

type Answer = { kind: 'page' | 'chapter' | 'finished'; bid?: string; offset?: number; chapter_id?: number; confirm?: boolean }

function Boundary({ book, here, chapterTitle, state }: Props & { state: AskState }) {
  const client = useQueryClient()
  const [changing, setChanging] = useState(false)
  const setGuard = useMutation({
    mutationFn: (guard_on: boolean) => editBook(book.id, { guard_on }),
    onSuccess: (data) => {
      client.setQueryData(['book', book.id], data)
      void client.invalidateQueries({ queryKey: ['ask', book.id] })
    },
  })
  if (!state.guard_on) {
    return (
      <div className="border-b border-line pb-2">
        <p>Answering from the whole book.</p>
        <Toggle label="Avoid spoilers" checked={false} onChange={() => setGuard.mutate(true)} />
      </div>
    )
  }
  if (state.needs_boundary || changing) {
    return <PlaceQuestion book={book} here={here} chapterTitle={chapterTitle} state={state} onDone={() => setChanging(false)} onCancel={changing && !state.needs_boundary ? () => setChanging(false) : undefined} onGuardOff={() => setGuard.mutate(false)} />
  }
  return (
    <div className="flex items-center justify-between gap-3 border-b border-line pb-2">
      <p data-testid="boundary">Answering up to {state.boundary!.label}</p>
      <Button className="-mr-3 shrink-0 underline underline-offset-4" onClick={() => setChanging(true)}>
        Change
      </Button>
    </div>
  )
}

function PlaceQuestion({ book, here, chapterTitle, state, onDone, onCancel, onGuardOff }: Pick<Props, 'book' | 'here' | 'chapterTitle'> & { state: AskState; onDone: () => void; onCancel?: () => void; onGuardOff: () => void }) {
  const client = useQueryClient()
  const [choice, setChoice] = useState<'page' | 'chapter' | 'finished' | 'other'>('page')
  const current = book.chapters.find((c) => c.start <= here.ordinal && here.ordinal <= c.end)
  const [chapterId, setChapterId] = useState(current?.id)
  const [percent, setPercent] = useState(Math.round((100 * here.ordinal) / Math.max(1, (book.block_count ?? 1) - 1)))
  const save = useMutation({
    mutationFn: async (confirm: boolean) => {
      let answer: Answer
      if (choice === 'page') answer = { kind: 'page', ...here.place }
      else if (choice === 'chapter') answer = { kind: 'chapter', chapter_id: chapterId }
      else if (choice === 'finished') answer = { kind: 'finished' }
      else {
        const ordinal = Math.round((percent / 100) * ((book.block_count ?? 1) - 1))
        const reply = await api<{ blocks: { id: string }[] }>(`/api/books/${book.id}/content?start=${ordinal}&end=${ordinal}`)
        answer = { kind: 'page', bid: reply.blocks[0].id }
      }
      return api<AskState>(`/api/books/${book.id}/ask/boundary`, { method: 'PUT', body: { ...answer, confirm } })
    },
    onSuccess: (data) => {
      client.setQueryData(['ask', book.id], data)
      void client.invalidateQueries({ queryKey: ['story', book.id] })
      onDone()
    },
  })
  const confirming = save.error instanceof ApiError && save.error.code === 'confirm_ahead'
  const pageText = here.page ? `, page ${book.page_labels[String(here.page)] ?? here.page}` : ''
  const seen = (start: number) => !book.hide_future_titles || start <= Math.max(here.ordinal, state.furthest?.ordinal ?? 0)
  const pick = (value: typeof choice) => {
    save.reset()
    setChoice(value)
  }
  return (
    <form
      onSubmit={(event) => {
        event.preventDefault()
        save.mutate(confirming)
      }}
    >
      <fieldset className="grid gap-1">
        <legend className="mb-2 font-serif text-xl">Where are you in the book?</legend>
        <Radio name="place" label={`This page (${chapterTitle || 'this chapter'}${pageText})`} checked={choice === 'page'} onChange={() => pick('page')} />
        <Radio name="place" label="The end of a chapter" checked={choice === 'chapter'} onChange={() => pick('chapter')} />
        {choice === 'chapter' && (
          <select aria-label="Chapter" className={`${inputLook} mb-2`} value={chapterId} onChange={(event) => { save.reset(); setChapterId(Number(event.target.value)) }}>
            {book.chapters.map((c, i) => (
              <option key={c.id} value={c.id}>
                {i + 1}. {seen(c.start) ? c.title || 'Untitled' : 'Title hidden'}
              </option>
            ))}
          </select>
        )}
        <Radio name="place" label="I have finished it" checked={choice === 'finished'} onChange={() => pick('finished')} />
        <Radio name="place" label="Somewhere else" checked={choice === 'other'} onChange={() => pick('other')} />
        {choice === 'other' && (
          <label className="mb-2 flex items-center gap-3 text-sm text-soft">
            <input type="range" aria-label="How far through" min={0} max={100} value={percent} onChange={(event) => { save.reset(); setPercent(Number(event.target.value)) }} />
            <span className="w-12 text-right tabular-nums">{percent}%</span>
          </label>
        )}
      </fieldset>
      {save.error && (
        <p role="alert" className="my-3 text-warn">
          {errorText(save.error)}
        </p>
      )}
      <div className="mt-3 flex flex-wrap items-center gap-2">
        <Button type="submit" kind="solid" disabled={save.isPending}>
          {confirming ? 'Set it anyway' : 'Continue'}
        </Button>
        {onCancel && <Button onClick={onCancel}>Cancel</Button>}
      </div>
      <button type="button" onClick={onGuardOff} className="mt-4 min-h-11 text-left text-sm text-soft underline underline-offset-4">
        Spoilers do not matter for this book
      </button>
    </form>
  )
}

function Radio({ label, ...input }: { label: string; name: string; checked: boolean; onChange: () => void }) {
  return (
    <label className="flex min-h-11 cursor-pointer items-center gap-3">
      <input type="radio" className="size-5 shrink-0 accent-ink" {...input} />
      {label}
    </label>
  )
}

// Questions and answers

function Questions({ book, initial, onJump, state }: Props & { state: AskState }) {
  const client = useQueryClient()
  const [text, setText] = useState(initial)
  const end = useRef<HTMLDivElement>(null)
  const refresh = () => client.invalidateQueries({ queryKey: ['ask', book.id] })
  const send = useMutation({
    mutationFn: (question: string) => api<Turn>(`/api/books/${book.id}/ask`, { method: 'POST', body: { question } }),
    onSuccess: async () => {
      setText('')
      await refresh()
    },
    onError: (error) => {
      if (error instanceof ApiError && error.code === 'needs_boundary') void refresh()
    },
  })
  const clear = useMutation({ mutationFn: () => api(`/api/books/${book.id}/ask`, { method: 'DELETE' }), onSuccess: refresh })
  const waiting = state.turns.some((turn) => turn.status === 'pending')
  useEffect(() => void end.current?.scrollIntoView({ block: 'nearest' }), [state.turns.length, waiting])
  return (
    <div className="grid gap-5">
      <ol className="grid gap-6" aria-live="polite">
        {state.turns.map((turn) => (
          <li key={turn.id}>
            <p className="mb-2 font-semibold">{turn.question}</p>
            <Reply turn={turn} onJump={onJump} />
          </li>
        ))}
      </ol>
      <div ref={end} />
      <form
        className="grid gap-2"
        onSubmit={(event) => {
          event.preventDefault()
          if (text.trim() && !waiting) send.mutate(text.trim())
        }}
      >
        <textarea aria-label="Your question" placeholder="Ask about what you have read" rows={3} maxLength={1000} className={inputLook} value={text} onChange={(event) => setText(event.target.value)} onKeyDown={(event) => { if (event.key === 'Enter' && !event.shiftKey) { event.preventDefault(); event.currentTarget.form?.requestSubmit() } }} />
        {send.error && <p role="alert">{errorText(send.error)}</p>}
        <div className="flex items-center justify-between">
          <Button type="submit" kind="solid" disabled={!text.trim() || waiting || send.isPending}>
            Ask
          </Button>
          {state.turns.length > 0 && !waiting && <Button onClick={() => clear.mutate()}>Clear questions</Button>}
        </div>
        <p className="text-sm text-soft">
          Answers come only from pages up to your place, and are checked before you see them. They can still be wrong. ${state.spent_usd.toFixed(2)} of ${state.cap_usd.toFixed(0)} used this month.
        </p>
      </form>
    </div>
  )
}

function Reply({ turn, onJump }: { turn: Turn; onJump: (bid: string) => void }) {
  if (turn.status === 'pending') return <p className="text-soft">Reading your pages and checking the answer</p>
  if (turn.status === 'failed') return <p role="alert">{turn.error}</p>
  if (!turn.sentences.length) return <p className="font-serif text-lg leading-relaxed">{turn.answer}</p>
  const numbers = new Map<string, number>()
  for (const ref of turn.sentences.flatMap((s) => s.refs)) if (!numbers.has(ref)) numbers.set(ref, numbers.size + 1)
  return (
    <div className="grid gap-2">
      <p className="font-serif text-lg leading-relaxed">{turn.sentences.map((sentence) => sentence.text).join(' ')}</p>
      <p className="flex flex-wrap items-center gap-3 text-sm text-soft">
        From your pages
        {[...numbers].map(([ref, number]) => (
          <button key={ref} type="button" aria-label={`Go to passage ${number}`} onClick={() => onJump(ref)} className="relative inline-flex h-6 min-w-6 items-center justify-center rounded border border-line px-1 text-xs after:absolute after:-inset-1.5">
            {number}
          </button>
        ))}
      </p>
    </div>
  )
}

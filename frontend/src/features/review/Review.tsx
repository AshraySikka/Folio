import { useEffect, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Button, Choices, Dialog, Field, Icon, inputLook, Notice, Waiting } from '../../components/ui'
import { api, errorText } from '../../lib/api'
import { editBook, fetchBook } from '../../lib/books'
import type { Block, BookDetail, Chapter, Job } from '../../lib/types'
import { Cover } from '../library/Library'

export default function Review() {
  const { id = '' } = useParams()
  const client = useQueryClient()
  const { data: book, error, refetch } = useQuery({
    queryKey: ['book', id],
    queryFn: () => fetchBook(id),
    refetchInterval: (query) => (query.state.data?.status === 'processing' ? 2000 : false),
  })
  if (error && !book) return <Notice onRetry={() => void refetch()}>{errorText(error)}</Notice>
  if (!book) return <Waiting />
  return (
    <main className="mx-auto max-w-3xl px-5 pb-24 pt-[calc(env(safe-area-inset-top)+12px)] sm:px-8">
      <Link to="/" className="-ml-2 inline-flex min-h-11 items-center gap-1 text-soft">
        <Icon name="back" /> Library
      </Link>
      {book.status === 'processing' && <Progress book={book} onDone={() => void client.invalidateQueries({ queryKey: ['book', id] })} />}
      {book.status === 'failed' && <Failed book={book} />}
      {(book.status === 'review' || book.status === 'ready') && <Form key={book.content_version} book={book} />}
    </main>
  )
}

function Progress({ book, onDone }: { book: BookDetail; onDone: () => void }) {
  const { data: job } = useQuery({ queryKey: ['job', book.id], queryFn: () => api<Job>(`/api/books/${book.id}/job`), refetchInterval: 1500 })
  const finished = job?.status === 'done' || job?.status === 'failed'
  useEffect(() => {
    if (finished) onDone()
  }, [finished, onDone])
  const percent = Math.round((job?.progress ?? 0) * 100)
  return (
    <div className="py-20">
      <h1 className="mb-6 font-serif text-3xl">{book.title}</h1>
      <div role="progressbar" aria-label="Converting" aria-valuenow={percent} aria-valuemin={0} aria-valuemax={100} className="h-1 bg-line">
        <div className="h-full bg-ink transition-[width] duration-200" style={{ width: `${percent}%` }} />
      </div>
      <p className="mt-3 text-soft">
        {job?.status === 'queued' ? 'Waiting to start' : (job?.stage ?? 'Starting')}
        {job?.detail && `. ${job.detail}`}
      </p>
      <p className="mt-8 max-w-md leading-relaxed text-soft">Scanned books are read page by page and can take a while. Keep this page open if the server sleeps when idle. If it stops, it carries on from the same page.</p>
    </div>
  )
}

function Failed({ book }: { book: BookDetail }) {
  const client = useQueryClient()
  const navigate = useNavigate()
  const again = useMutation({ mutationFn: () => api(`/api/books/${book.id}/reprocess`, { method: 'POST' }), onSuccess: () => client.invalidateQueries({ queryKey: ['book', book.id] }) })
  const remove = useMutation({
    mutationFn: () => api(`/api/books/${book.id}`, { method: 'DELETE' }),
    onSuccess: async () => {
      await client.invalidateQueries({ queryKey: ['library'] })
      void navigate('/')
    },
  })
  return (
    <div className="max-w-lg py-20">
      <h1 className="mb-4 font-serif text-3xl">This book could not be added</h1>
      <p className="mb-1 text-soft">{book.title}</p>
      <p className="mb-8 leading-relaxed">{book.error}</p>
      <div className="flex gap-2">
        <Button kind="solid" onClick={() => remove.mutate()}>
          Remove it
        </Button>
        <Button kind="line" onClick={() => again.mutate()}>
          Try again
        </Button>
      </div>
      {(again.error ?? remove.error) && <p role="alert">{errorText(again.error ?? remove.error)}</p>}
    </div>
  )
}

function Form({ book }: { book: BookDetail }) {
  const client = useQueryClient()
  const navigate = useNavigate()
  const [title, setTitle] = useState(book.title)
  const [author, setAuthor] = useState(book.author ?? '')
  const [mode, setMode] = useState(book.mode ?? 'text')
  const [splitting, setSplitting] = useState<Chapter | null>(null)
  const accept = useMutation({
    mutationFn: () => editBook(book.id, { title, author, mode, accept: true }),
    onSuccess: (data) => {
      client.setQueryData(['book', book.id], data)
      void client.invalidateQueries({ queryKey: ['library'] })
      void navigate(`/read/${book.id}`)
    },
  })
  const edit = useMutation({
    mutationFn: ({ chapter, ...body }: { chapter: Chapter; action: 'rename' | 'merge' | 'split'; title?: string; bid?: string }) => editBook(book.id, body, `/chapters/${chapter.id}`),
    onSuccess: (data) => client.setQueryData(['book', book.id], data),
  })
  const warnings = book.warnings as string[]
  return (
    <form
      onSubmit={(event) => {
        event.preventDefault()
        accept.mutate()
      }}
    >
      <h1 className="mb-8 mt-4 font-serif text-3xl">{book.status === 'review' ? 'Check your book' : 'Edit your book'}</h1>
      <div className="flex gap-6 sm:gap-10">
        <Cover book={book} className="w-28 self-start sm:w-40" />
        <div className="grid flex-1 content-start gap-4">
          <Field label="Title">{(id) => <input id={id} required maxLength={500} className={inputLook} value={title} onChange={(event) => setTitle(event.target.value)} />}</Field>
          <Field label="Author">{(id) => <input id={id} maxLength={500} className={inputLook} value={author} onChange={(event) => setAuthor(event.target.value)} />}</Field>
        </div>
      </div>
      {warnings.length > 0 && (
        <section className="mt-8">
          <h2 className="mb-2 text-sm text-soft">Worth knowing</h2>
          <ul className="grid gap-1.5 leading-snug">
            {warnings.map((text) => (
              <li key={text}>{text}</li>
            ))}
          </ul>
        </section>
      )}
      {book.format === 'pdf' && (
        <section className="mt-8 max-w-md">
          <h2 className="mb-2 text-sm text-soft">How to read it</h2>
          <Choices label="How to read it" value={mode} onChange={setMode} options={[{ value: 'text', label: 'As text' }, { value: 'original', label: 'Original pages' }]} />
          <p className="mt-2 text-sm text-soft">Text can be resized and highlighted. Original pages suit tables, formulas and papers. You can switch later.</p>
        </section>
      )}
      <section className="mt-10">
        <h2 className="mb-2 text-sm text-soft">{book.chapters.length === 1 ? '1 chapter' : `${book.chapters.length} chapters`}</h2>
        <ol className="divide-y divide-line border-y border-line">
          {book.chapters.map((chapter, i) => (
            <li key={chapter.id} className="flex flex-wrap items-center gap-x-2">
              <input
                aria-label={`Title of chapter ${i + 1}`} defaultValue={chapter.title} maxLength={500}
                onBlur={(event) => event.target.value.trim() !== chapter.title && edit.mutate({ chapter, action: 'rename', title: event.target.value })}
                onKeyDown={(event) => { if (event.key === 'Enter') { event.preventDefault(); event.currentTarget.blur() } }}
                className="min-h-12 min-w-40 flex-1 bg-transparent font-serif text-lg"
              />
              <span className="text-sm">
                {i > 0 && <Button onClick={() => edit.mutate({ chapter, action: 'merge' })}>Join to previous</Button>}
                {chapter.end > chapter.start && <Button onClick={() => setSplitting(chapter)}>Split</Button>}
              </span>
            </li>
          ))}
        </ol>
      </section>
      {(accept.error ?? edit.error) && <p role="alert" className="mt-4">{errorText(accept.error ?? edit.error)}</p>}
      <div className="sticky bottom-0 mt-8 bg-paper pb-[calc(env(safe-area-inset-bottom)+12px)] pt-3">
        <Button type="submit" kind="solid" className="w-full sm:w-auto" disabled={accept.isPending}>
          {book.status === 'review' ? 'Start reading' : 'Save and read'}
        </Button>
      </div>
      {splitting && (
        <Split
          book={book} chapter={splitting} onClose={() => setSplitting(null)}
          onPick={(bid) => { edit.mutate({ chapter: splitting, action: 'split', bid }); setSplitting(null) }}
        />
      )}
    </form>
  )
}

function Split({ book, chapter, onPick, onClose }: { book: BookDetail; chapter: Chapter; onPick: (bid: string) => void; onClose: () => void }) {
  const { data, error } = useQuery({
    queryKey: ['split', book.id, chapter.start, chapter.end],
    queryFn: () => api<{ blocks: Block[] }>(`/api/books/${book.id}/content?start=${chapter.start + 1}&end=${chapter.end}`),
  })
  return (
    <Dialog title="Where does the new chapter start?" onClose={onClose}>
      {error && <Notice>{errorText(error)}</Notice>}
      {!data && !error && <Waiting />}
      <ul className="divide-y divide-line">
        {data?.blocks.filter((b) => b.x).map((block) => (
          <li key={block.id}>
            <button type="button" onClick={() => onPick(block.id)} className={`min-h-11 w-full py-2 text-left font-serif leading-snug ${block.t === 'heading' ? 'font-semibold' : ''}`}>
              <span className="line-clamp-2">{block.x}</span>
            </button>
          </li>
        ))}
      </ul>
    </Dialog>
  )
}

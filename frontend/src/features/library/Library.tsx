import { useMemo, useRef, useState } from 'react'
import { Link } from 'react-router'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Button, Choices, Dialog, Icon, IconButton, inputLook, Notice, Waiting } from '../../components/ui'
import { APP_NAME } from '../../config'
import { api, coverUrl, errorText } from '../../lib/api'
import { downloadedBooks, fetchLibrary } from '../../lib/books'
import { setPreferences, usePreferences, type Preferences } from '../../lib/preferences'
import { useSyncStatus } from '../../lib/sync'
import type { Book, Job } from '../../lib/types'
import { BookDialog } from './BookDialog'
import { Goal } from './Goal'
import { InstallHint } from './InstallHint'
import { SearchResults } from './SearchResults'
import { dismissUpload, uploadBook, useUploads } from './upload'

type Filter = 'all' | 'unread' | 'reading' | 'finished'

export default function Library() {
  const client = useQueryClient()
  const { libraryView, librarySort } = usePreferences()
  const { online, waiting } = useSyncStatus()
  const uploads = useUploads((s) => s.uploads)
  const [filter, setFilter] = useState<Filter>('all')
  const [label, setLabel] = useState('')
  const [query, setQuery] = useState('')
  const [open, setOpen] = useState<string | null>(null)
  const [arranging, setArranging] = useState(false)
  const picker = useRef<HTMLInputElement>(null)
  const { data: books, error, refetch } = useQuery({
    queryKey: ['library'],
    queryFn: fetchLibrary,
    refetchInterval: (state) => (state.state.data?.some((b) => b.status === 'processing') ? 2500 : false),
  })
  const { data: saved } = useQuery({ queryKey: ['downloaded'], queryFn: downloadedBooks })

  const labels = useMemo(() => [...new Set(books?.flatMap((b) => [...b.collections, ...b.tags]))].sort(), [books])
  const shown = useMemo(() => arrange(books ?? [], filter, label, librarySort), [books, filter, label, librarySort])
  const current = books?.find((b) => b.reading_state === 'reading' && b.status === 'ready')
  const add = (files: FileList | null) => {
    for (const file of files ?? []) void uploadBook(file, () => void client.invalidateQueries({ queryKey: ['library'] }))
    if (picker.current) picker.current.value = ''
  }
  const chosen = books?.find((b) => b.id === open)

  return (
    <div className="mx-auto max-w-6xl px-5 pb-24 pt-[calc(env(safe-area-inset-top)+16px)] sm:px-10">
      <header className="flex items-center gap-1">
        <h1 className="mr-auto font-serif text-2xl">{APP_NAME}</h1>
        <Link to="/words" className="inline-flex min-h-11 items-center px-3">
          Words
        </Link>
        <Link to="/settings" aria-label="Settings" className="grid size-11 place-items-center rounded-full hover:bg-line/50">
          <Icon name="settings" />
        </Link>
        <input ref={picker} type="file" multiple hidden accept=".pdf,.epub,application/pdf,application/epub+zip" onChange={(event) => add(event.target.files)} data-testid="file" />
        <Button kind="solid" className="ml-2" onClick={() => picker.current?.click()}>
          Add book
        </Button>
      </header>

      {(!online || waiting > 0) && (
        <p role="status" className="mt-3 text-sm text-soft">
          {online ? 'Saving your changes' : 'You are offline. Books saved on this device still open, and changes are sent later.'}
        </p>
      )}
      <InstallHint />
      {uploads.map((upload) => (
        <div key={upload.key} role="status" className="mt-4 flex items-center gap-3 border-b border-line pb-3">
          <span className="min-w-0 flex-1 truncate">{upload.name}</span>
          <span className={upload.error ? 'text-warn' : 'tabular-nums text-soft'}>{upload.error ?? `Uploading ${Math.round(upload.progress * 100)}%`}</span>
          {upload.error && (
            <IconButton label="Dismiss" onClick={() => dismissUpload(upload.key)}>
              <Icon name="close" />
            </IconButton>
          )}
        </div>
      ))}

      {error && !books && <Notice onRetry={() => void refetch()}>{errorText(error)}</Notice>}
      {!books && !error && <Waiting label="Opening your library" />}

      {books && books.length === 0 && !uploads.length && (
        <div className="max-w-md py-24">
          <h2 className="mb-3 font-serif text-3xl">Add your first book</h2>
          <p className="mb-6 leading-relaxed text-soft">Choose a PDF or an EPUB without copy protection. It stays private to your account.</p>
          <div className="flex flex-wrap gap-2">
            <Button kind="solid" onClick={() => picker.current?.click()}>
              Choose a file
            </Button>
            <Link to="/kindle" className="inline-flex min-h-11 items-center px-4 underline underline-offset-4">
              Import from Kindle
            </Link>
          </div>
        </div>
      )}

      {books && books.length > 0 && (
        <>
          <Goal />
          {current && !query && (
            <Link to={`/read/${current.id}`} className="mt-8 flex items-end gap-6 sm:gap-8" aria-label={`Continue reading ${current.title}`}>
              <Cover book={current} className="w-32 sm:w-44" />
              <div className="min-w-0 pb-2">
                <p className="text-sm text-soft">Continue reading</p>
                <p className="mt-1 text-balance font-serif text-2xl leading-tight sm:text-4xl">{current.title}</p>
                <p className="mt-1 text-soft">{current.author}</p>
                <p className="mt-4 text-sm tabular-nums text-soft">{Math.round(current.progress * 100)}% read</p>
              </div>
            </Link>
          )}
          <div className="mt-12 flex flex-wrap items-center gap-2">
            <input type="search" aria-label="Search your library" placeholder="Search titles, text and notes" className={`${inputLook} mr-auto max-w-sm rounded-full px-4`} value={query} onChange={(event) => setQuery(event.target.value)} />
            <Button onClick={() => setArranging(true)}>{filter === 'all' && !label ? 'Arrange' : `Showing ${label || filter}`}</Button>
          </div>
          {query.trim().length > 1 ? (
            <SearchResults query={query.trim()} />
          ) : (
            <Shelf books={shown} view={libraryView} saved={saved} onOpen={setOpen} />
          )}
          <Link to="/kindle" className="mt-16 inline-flex min-h-11 items-center text-sm text-soft underline underline-offset-4">
            Import from Kindle
          </Link>
        </>
      )}

      {chosen && <BookDialog book={chosen} saved={saved?.has(chosen.id) ?? false} labels={labels} onClose={() => setOpen(null)} />}
      {arranging && (
        <Dialog title="Arrange" onClose={() => setArranging(false)}>
          <div className="grid gap-5">
            <Choices label="Show" value={filter} onChange={setFilter} options={(['all', 'unread', 'reading', 'finished'] as const).map((value) => ({ value, label: value[0].toUpperCase() + value.slice(1) }))} />
            <Choices label="View" value={libraryView} onChange={(value) => setPreferences({ libraryView: value })} options={[{ value: 'grid', label: 'Covers' }, { value: 'list', label: 'List' }]} />
            <Choices label="Sort by" value={librarySort} onChange={(value) => setPreferences({ librarySort: value })} options={[{ value: 'recent', label: 'Recent' }, { value: 'title', label: 'Title' }, { value: 'author', label: 'Author' }, { value: 'added', label: 'Added' }]} />
            {labels.length > 0 && (
              <label className="grid gap-1.5 text-sm text-soft">
                Collection or tag
                <select className={inputLook} value={label} onChange={(event) => setLabel(event.target.value)}>
                  <option value="">Any</option>
                  {labels.map((name) => (
                    <option key={name}>{name}</option>
                  ))}
                </select>
              </label>
            )}
            <Button kind="solid" onClick={() => setArranging(false)}>
              Done
            </Button>
          </div>
        </Dialog>
      )}
    </div>
  )
}

export function arrange(books: Book[], filter: Filter, label: string, sort: Preferences['librarySort']): Book[] {
  const surname = (author = '') => author.split(',')[0].trim().split(' ').at(-1) ?? ''
  const order: Record<Preferences['librarySort'], (a: Book, b: Book) => number> = {
    recent: () => 0, // the server already sorts by last opened
    title: (a, b) => a.title.replace(/^(the|an?) /i, '').localeCompare(b.title.replace(/^(the|an?) /i, '')),
    author: (a, b) => surname(a.author).localeCompare(surname(b.author)) || a.title.localeCompare(b.title),
    added: (a, b) => b.created_at.localeCompare(a.created_at),
  }
  return books.filter((b) => (filter === 'all' || b.reading_state === filter) && (!label || b.tags.includes(label) || b.collections.includes(label))).sort(order[sort])
}

function Shelf({ books, view, saved, onOpen }: { books: Book[]; view: 'grid' | 'list'; saved?: Set<string>; onOpen: (id: string) => void }) {
  if (!books.length) return <p className="py-16 text-center text-soft">No books match.</p>
  const list = view === 'list'
  return (
    <ul className={list ? 'mt-6 divide-y divide-line border-y border-line' : 'mt-8 grid grid-cols-[repeat(auto-fill,minmax(130px,1fr))] gap-x-6 gap-y-10 sm:grid-cols-[repeat(auto-fill,minmax(150px,1fr))] sm:gap-x-8'}>
      {books.map((book) => (
        <li key={book.id} className={list ? 'flex items-center gap-4 py-3' : ''}>
          <Link to={destination(book)} className={list ? 'flex min-w-0 flex-1 items-center gap-4' : 'block'}>
            <Cover book={book} className={list ? 'w-12' : 'w-full'} />
            <span className={list ? 'min-w-0' : 'mt-3 block'}>
              <span className="line-clamp-2 font-serif text-lg leading-snug">{book.title}</span>
              <span className="line-clamp-1 text-sm text-soft">{book.author}</span>
            </span>
          </Link>
          <div className="flex items-center justify-between text-sm text-soft">
            <Status book={book} saved={saved?.has(book.id) ?? false} />
            <IconButton label={`Options for ${book.title}`} className={list ? '' : '-mr-3'} onClick={() => onOpen(book.id)}>
              <Icon name="more" />
            </IconButton>
          </div>
        </li>
      ))}
    </ul>
  )
}

export const destination = (book: Book) => (book.status === 'ready' ? `/read/${book.id}` : `/books/${book.id}/review`)

export function Cover({ book, className }: { book: Book; className: string }) {
  if (!book.cover_version) return <span aria-hidden="true" className={`block aspect-[2/3] shrink-0 bg-line/60 ${className}`} />
  return <img src={coverUrl(book)} alt="" loading="lazy" className={`block aspect-[2/3] shrink-0 object-cover shadow-[0_1px_5px_rgb(0_0_0/0.18)] ${className}`} />
}

function Status({ book, saved }: { book: Book; saved: boolean }) {
  const { data: job } = useQuery({
    queryKey: ['job', book.id],
    queryFn: () => api<Job>(`/api/books/${book.id}/job`),
    enabled: book.status === 'processing',
    refetchInterval: 2000,
  })
  if (book.status === 'processing') return <span className="tabular-nums">Converting {Math.round((job?.progress ?? 0) * 100)}%</span>
  if (book.status === 'failed') return <span className="text-warn">Could not be added</span>
  if (book.status === 'review') return <span>Ready to review</span>
  const read = { finished: 'Finished', reading: `${Math.round(book.progress * 100)}%`, unread: 'Unread' }[book.reading_state] ?? ''
  return (
    <span className="flex items-center gap-1.5 tabular-nums">
      {read}
      {saved && (
        <span role="img" aria-label="On this device" className="[&_svg]:size-4">
          <Icon name="down" />
        </span>
      )}
    </span>
  )
}

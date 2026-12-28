import { useDeferredValue } from 'react'
import { useNavigate } from 'react-router'
import { useQuery } from '@tanstack/react-query'
import { Notice, Waiting } from '../../components/ui'
import { api, errorText } from '../../lib/api'
import { db } from '../../lib/db'
import type { components } from '../../lib/schema'

type Result = components['schemas']['LibrarySearchResult']

export function SearchResults({ query }: { query: string }) {
  const text = useDeferredValue(query)
  const navigate = useNavigate()
  const { data, error, isPending } = useQuery({ queryKey: ['library-search', text], queryFn: () => api<Result>(`/api/search?q=${encodeURIComponent(text)}`), staleTime: 60_000 })
  if (error) return <Notice>{errorText(error)}</Notice>
  if (isPending) return <Waiting label="Searching" />
  const go = async (book: string, bid?: string, ordinal?: number, offset = 0) => {
    // The reader opens at this device's saved place, so a result is opened by moving that place.
    if (bid && ordinal !== undefined) await (await db()).put('positions', { book, bid, offset, ordinal, reached: ordinal, at: new Date().toISOString() })
    void navigate(`/read/${book}`)
  }
  const row = 'block w-full py-3 text-left'
  return (
    <div className="mt-6 grid max-w-3xl gap-8" aria-live="polite">
      {data.books.length > 0 && (
        <Section title="Books">
          {data.books.map((book) => (
            <button key={book.id} type="button" className={row} onClick={() => void go(book.id)}>
              <span className="font-serif text-lg">{book.title}</span> <span className="text-soft">{book.author}</span>
            </button>
          ))}
        </Section>
      )}
      {data.notes.length > 0 && (
        <Section title="Notes and highlights">
          {data.notes.map((item) => (
            <button key={item.id} type="button" className={row} onClick={() => void go(item.book_id)}>
              <span className="line-clamp-2 font-serif">{item.text}</span>
              {item.note && <span className="block">{item.note}</span>}
              <span className="text-sm text-soft">{item.book_title}</span>
            </button>
          ))}
        </Section>
      )}
      {data.passages.length > 0 && (
        <Section title="In the text">
          {data.passages.map((hit) => (
            <button key={hit.book_id + hit.bid} type="button" className={row} onClick={() => void go(hit.book_id, hit.bid, hit.ordinal, hit.offset)}>
              <span className="line-clamp-3 font-serif leading-snug">
                {hit.before}
                <strong>{hit.match}</strong>
                {hit.after}
              </span>
              <span className="text-sm text-soft">{hit.book_title}</span>
            </button>
          ))}
        </Section>
      )}
      {!data.books.length && !data.notes.length && !data.passages.length && <p className="py-8 text-soft">Nothing found.</p>}
      {data.hidden_ahead > 0 && <p className="text-sm text-soft">Some matches come after the furthest page you have read, so they are not shown. Search inside the book to see them.</p>}
    </div>
  )
}

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section>
      <h2 className="mb-1 text-sm text-soft">{title}</h2>
      <div className="divide-y divide-line border-y border-line">{children}</div>
    </section>
  )
}

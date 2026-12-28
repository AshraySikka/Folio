import { useState, type ReactNode } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Button, Icon, IconButton, inputLook, Notice, Panel, Toggle, Waiting } from '../../components/ui'
import { api, errorText } from '../../lib/api'
import type { BookDetail, Bookmark, Highlight, Place, SearchHit } from '../../lib/types'
import type { Marks } from './useBookText'

export type Jump = (place: Place, ordinal: number) => void
export const COLOURS = { sand: 'Sand', sage: 'Sage', sky: 'Blue', rose: 'Rose' } as const

export function pageLabel(book: BookDetail, page: number | null | undefined): string {
  return page ? `Page ${book.page_labels[String(page)] ?? page}` : ''
}

export function ContentsPanel({ book, ordinal, furthest, bookmarks, onJump, onRemoveBookmark, onHideTitles, onClose }: {
  book: BookDetail
  ordinal: number
  furthest: number
  bookmarks: Bookmark[]
  onJump: Jump
  onRemoveBookmark: (id: string) => void
  onHideTitles: (hide: boolean) => void
  onClose: () => void
}) {
  return (
    <Panel title="Contents" onClose={onClose}>
      {bookmarks.length > 0 && (
        <section className="mb-6">
          <h3 className="mb-1 text-sm text-soft">Bookmarks</h3>
          <ul className="divide-y divide-line border-y border-line">
            {bookmarks.map((mark) => (
              <li key={mark.id} className="flex items-center">
                <button type="button" className="min-h-12 flex-1 py-2 text-left font-serif" onClick={() => onJump({ bid: mark.bid, offset: mark.offset ?? 0 }, mark.ordinal ?? 0)}>
                  {mark.snippet || 'Bookmark'}
                </button>
                <IconButton label="Remove bookmark" onClick={() => onRemoveBookmark(mark.id!)}>
                  <Icon name="trash" />
                </IconButton>
              </li>
            ))}
          </ul>
        </section>
      )}
      <ol>
        {book.chapters.map((chapter, i) => {
          const here = chapter.start <= ordinal && ordinal <= chapter.end
          const hidden = book.hide_future_titles && chapter.start > Math.max(furthest, ordinal)
          return (
            <li key={chapter.id}>
              <button type="button" aria-current={here || undefined} onClick={() => onJump({ bid: '', offset: 0 }, chapter.start)} className={`flex min-h-12 w-full items-center gap-3 py-2 text-left ${here ? 'font-semibold' : ''} ${chapter.start > furthest ? 'text-soft' : ''}`}>
                <span className="w-7 shrink-0 text-sm tabular-nums text-soft">{i + 1}</span>
                <span className="font-serif text-lg leading-snug">{hidden ? 'Title hidden' : chapter.title || 'Untitled'}</span>
              </button>
            </li>
          )
        })}
      </ol>
      <div className="mt-4 border-t border-line pt-2">
        <Toggle label="Hide titles of unread chapters" hint="Chapter titles can give away what happens." checked={book.hide_future_titles ?? false} onChange={onHideTitles} />
      </div>
    </Panel>
  )
}

export function SearchPanel({ book, onJump, onClose }: { book: BookDetail; onJump: Jump; onClose: () => void }) {
  const [text, setText] = useState('')
  const [query, setQuery] = useState('')
  const [ahead, setAhead] = useState(false)
  const { data, error, isFetching } = useQuery({
    queryKey: ['search', book.id, query, ahead],
    queryFn: () => api<{ results: SearchHit[]; hidden_ahead: number }>(`/api/books/${book.id}/search?q=${encodeURIComponent(query)}${ahead ? '&ahead=1' : ''}`),
    enabled: query.length > 1,
  })
  return (
    <Panel title="Search" onClose={onClose}>
      <form
        role="search"
        onSubmit={(event) => {
          event.preventDefault()
          setAhead(false)
          setQuery(text.trim())
        }}
        className="flex gap-2"
      >
        <input autoFocus type="search" enterKeyHint="search" aria-label="Search this book" className={inputLook} value={text} onChange={(event) => setText(event.target.value)} />
        <Button type="submit" kind="solid">
          Search
        </Button>
      </form>
      {error && <Notice>{errorText(error)}</Notice>}
      {isFetching && <Waiting label="Searching" />}
      {data && !isFetching && (
        <div aria-live="polite">
          <p className="py-3 text-sm text-soft">{data.results.length === 1 ? '1 result' : `${data.results.length} results`}</p>
          <ul className="divide-y divide-line">
            {data.results.map((hit) => (
              <li key={`${hit.bid}-${hit.offset}`}>
                <button type="button" className="w-full py-3 text-left font-serif leading-snug" onClick={() => onJump({ bid: hit.bid, offset: hit.offset }, hit.ordinal)}>
                  {hit.before}
                  <strong>{hit.match}</strong>
                  {hit.after}
                  {hit.page && <span className="mt-1 block font-sans text-sm text-soft">{pageLabel(book, hit.page)}</span>}
                </button>
              </li>
            ))}
          </ul>
          {data.hidden_ahead > 0 && (
            <div className="mt-4 border-t border-line pt-4 text-sm">
              <p className="mb-3 text-soft">More matches come after the furthest page you have read. They may give things away.</p>
              <Button kind="line" onClick={() => setAhead(true)}>
                Show them anyway
              </Button>
            </div>
          )}
        </div>
      )}
    </Panel>
  )
}

export function NotesPanel({ book, marks, onJump, onEdit, onClose }: { book: BookDetail; marks: Marks; onJump: Jump; onEdit: (item: Highlight) => void; onClose: () => void }) {
  const { highlights } = marks
  let last = ''
  return (
    <Panel
      title="Notes"
      onClose={onClose}
      actions={
        highlights.length > 0 && (
          <a className="inline-flex min-h-11 items-center px-3 text-sm underline underline-offset-4" href={`/api/books/${book.id}/notes.md`} download={`${book.title}.md`}>
            Export
          </a>
        )
      }
    >
      {!highlights.length && <p className="py-6 text-soft">Select a passage to highlight it or add a note.</p>}
      {highlights.map((item) => {
        const chapter = item.detached ? 'No longer found in the text' : (book.chapters.find((c) => c.start <= item.ordinal! && item.ordinal! <= c.end)?.title ?? '')
        const heading = chapter !== last ? <h3 className="mb-2 mt-6 text-sm text-soft first:mt-0">{chapter}</h3> : null
        last = chapter
        return (
          <div key={item.id}>
            {heading}
            <article className="border-t border-line py-3">
              <button type="button" disabled={item.detached} onClick={() => onJump({ bid: item.start_bid!, offset: item.start_offset ?? 0 }, item.ordinal!)} className="reading w-full text-left font-serif leading-snug">
                <mark className={item.colour}>{item.text}</mark>
              </button>
              {item.note && <p className="mt-2 whitespace-pre-line">{item.note}</p>}
              <div className="-ml-3 mt-1 flex text-sm">
                <Button onClick={() => onEdit(item)}>{item.note ? 'Edit note' : 'Add note'}</Button>
                <Button onClick={() => marks.removeHighlight(item.id!)}>Remove</Button>
                {item.source === 'kindle' && <span className="ml-auto self-center text-soft">From Kindle</span>}
              </div>
            </article>
          </div>
        )
      })}
    </Panel>
  )
}

export function OverviewPanel({ pages, current, onPick, onClose, title }: { pages: { start: Place; text: string }[]; current: number; onPick: (place: Place) => void; onClose: () => void; title: ReactNode }) {
  return (
    <div role="dialog" aria-modal="true" aria-label="Pages in this chapter" className="appear fixed inset-0 z-40 flex flex-col bg-paper pt-[env(safe-area-inset-top)]">
      <header className="flex items-center py-2 pl-5 pr-2">
        <h2 className="mr-auto truncate font-serif text-xl">{title}</h2>
        <IconButton label="Close" onClick={onClose} autoFocus>
          <Icon name="close" />
        </IconButton>
      </header>
      <ul className="grid flex-1 auto-rows-min grid-cols-[repeat(auto-fill,minmax(130px,1fr))] gap-5 overflow-y-auto px-5 pb-10 pt-2">
        {pages.map((page, i) => (
          <li key={i}>
            <button type="button" aria-label={`Page ${i + 1} of this chapter`} aria-current={i === current || undefined} onClick={() => onPick(page.start)} className={`block aspect-[3/4] w-full overflow-hidden border bg-raised p-3 text-left font-serif text-[8px] leading-[1.5] ${i === current ? 'border-ink ring-1 ring-ink' : 'border-line'}`}>
              {page.text}
            </button>
            <p className="mt-1 text-center text-sm tabular-nums text-soft">{i + 1}</p>
          </li>
        ))}
      </ul>
    </div>
  )
}

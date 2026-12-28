import { lazy, Suspense, useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { useNavigate, useParams } from 'react-router'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Button, Dialog, Icon, IconButton, Notice, Waiting } from '../../components/ui'
import { api, errorText } from '../../lib/api'
import { editBook } from '../../lib/books'
import { db, keep, kept, type SavedPosition } from '../../lib/db'
import { FOOTERS, setPreferences, usePreferences } from '../../lib/preferences'
import type { Block, BookDetail, Highlight, Place } from '../../lib/types'
import { AskPanel } from '../ask/AskPanel'
import { AaPanel } from './AaPanel'
import { useGestures, type Zone } from './gestures'
import { ContentsPanel, NotesPanel, OverviewPanel, SearchPanel, type Jump } from './panels'
import { useReadAloud } from './readAloud'
import { NoteEditor, SelectionBar, useSelection } from './selection'
import { countWords, type Decoration } from './text'
import { minutesLeft, Tracker } from './tracker'
import { useBook, useBookText, useChapterText, useMarks } from './useBookText'
import { useFrame, useScreen, useTypography } from './useScreen'
import { PagedView, ScrollView, type Arrival, type Kind, type View } from './views'

const OriginalPages = lazy(() => import('./OriginalPages'))

export default function Reader() {
  const { id = '' } = useParams()
  const navigate = useNavigate()
  const { data: book, error, refetch } = useBook(id)
  const [here, setHere] = useState<SavedPosition | null | undefined>()
  useEffect(() => {
    void db()
      .then((base) => base.get('positions', id))
      .then((saved) => setHere(saved ?? null))
      .catch(() => setHere(null))
  }, [id])
  useEffect(() => {
    if (book && (book.status === 'review' || book.status === 'failed' || book.content_version === 0)) void navigate(`/books/${id}/review`, { replace: true })
  }, [book, id, navigate])

  if (error && !book) return <Notice onRetry={() => void refetch()}>{errorText(error)}</Notice>
  if (!book || here === undefined || !book.chapters.length) return <Waiting label="Opening" />
  if (book.mode === 'original') {
    return (
      <Suspense fallback={<Waiting label="Opening" />}>
        <OriginalPages key={book.id} book={book} />
      </Suspense>
    )
  }
  return <TextReader key={`${book.id}:${book.content_version}`} book={book} opening={openingPlace(book, here)} />
}

/** Whichever is newer: this device's place or the one from the account. */
export function openingPlace(book: BookDetail, here: SavedPosition | null): { place: Place | 'start'; ordinal: number; fresh: boolean } {
  const there = book.position
  if (here && (!there || Date.parse(here.at) >= Date.parse(there.at))) return { place: { bid: here.bid, offset: here.offset }, ordinal: here.ordinal, fresh: false }
  if (there) return { place: { bid: there.bid, offset: there.offset }, ordinal: there.ordinal, fresh: false }
  const first = book.chapters.find((chapter) => chapter.kind !== 'front') ?? book.chapters[0]
  return { place: 'start', ordinal: first.start, fresh: true }
}

type PanelName = 'contents' | 'search' | 'type' | 'notes' | 'ask' | 'overview'

function TextReader({ book, opening }: { book: BookDetail; opening: ReturnType<typeof openingPlace> }) {
  const navigate = useNavigate()
  const client = useQueryClient()
  const preferences = usePreferences()
  const screen = useScreen()
  const type = useTypography()
  const frame = useFrame(screen)
  const view = useRef<View>(null)
  const [surface, setSurface] = useState<HTMLDivElement | null>(null)

  const chapterAt = useCallback((ordinal: number) => Math.max(0, book.chapters.findIndex((c) => c.start <= ordinal && ordinal <= c.end)), [book])
  const [chapterIndex, setChapterIndex] = useState(() => chapterAt(opening.ordinal))
  const [arrival, setArrival] = useState<Arrival>({ to: opening.place, kind: opening.fresh ? 'turn' : 'open', key: 0 })
  const chapter = book.chapters[chapterIndex]
  const { all, checked } = useBookText(book.id, book.content_version)
  const { blocks, error, retry } = useChapterText(book.id, chapter, book.content_version, all, checked)
  const marks = useMarks(book.id)

  const [controls, setControls] = useState(false)
  const [panel, setPanel] = useState<PanelName | null>(null)
  const [question, setQuestion] = useState('')
  const [editing, setEditing] = useState<Highlight | null>(null)
  const [note, setNote] = useState<Block | null>(null)
  const [found, setFound] = useState<{ bid: string; start: number; end: number } | null>(null)
  const [back, setBack] = useState<{ place: Place; ordinal: number }[]>([])
  const [at, setAt] = useState({ start: { bid: '', offset: 0 }, end: { bid: '', offset: 0 }, ordinal: opening.ordinal, reached: opening.ordinal })
  const [furthest, setFurthest] = useState(book.position?.furthest ?? -1)
  const [offerFurthest, setOfferFurthest] = useState(() => (book.position?.furthest ?? 0) > opening.ordinal + 60)
  const [selected, clearSelection] = useSelection(surface)

  const tracker = useRef<Tracker | null>(null)
  useEffect(() => {
    tracker.current = new Tracker(book.id)
    return () => {
      tracker.current?.stop()
      void client.invalidateQueries({ queryKey: ['library'] })
    }
  }, [book.id, client])

  const ordinals = useMemo(() => new Map((all ?? blocks ?? []).map((b) => [b.id, b.n])), [all, blocks])

  const onShown = useCallback(
    (start: Place, end: Place, text: string, kind: Kind) => {
      const ordinal = ordinals.get(start.bid) ?? 0
      const reached = ordinals.get(end.bid) ?? ordinal
      setAt({ start, end, ordinal, reached })
      if (kind === 'turn') setFurthest((old) => (ordinal <= old + 1 || old < 0 ? Math.max(old, reached) : old))
      const report = () => tracker.current?.show({ start, end, ordinal, reached, text }, kind)
      // The first page is laid out before the tracker's effect has run.
      if (tracker.current) report()
      else queueMicrotask(report)
    },
    [ordinals],
  )

  const arrive = useCallback((index: number, to: Arrival['to'], kind: Kind) => {
    setChapterIndex(index)
    setArrival((old) => ({ to, kind, key: old.key + 1 }))
  }, [])

  const next = useCallback(() => {
    if (view.current?.next()) return true
    if (chapterIndex >= book.chapters.length - 1) return false
    arrive(chapterIndex + 1, 'start', 'turn')
    return true
  }, [arrive, book.chapters.length, chapterIndex])
  const previous = useCallback(() => {
    if (view.current?.previous()) return
    if (chapterIndex > 0) arrive(chapterIndex - 1, 'end', 'turn')
  }, [arrive, chapterIndex])

  const jump: Jump = useCallback(
    (place, ordinal) => {
      if (at.start.bid) setBack((stack) => [...stack.slice(-9), { place: at.start, ordinal: at.ordinal }])
      setPanel(null)
      setControls(false)
      const index = chapterAt(ordinal)
      const to = place.bid ? place : 'start'
      if (index === chapterIndex && typeof to === 'object') view.current?.go(to, 'jump')
      else arrive(index, to, 'jump')
    },
    [arrive, at, chapterAt, chapterIndex],
  )
  const jumpToBlock = useCallback(
    (bid: string) => {
      const ordinal = ordinals.get(bid)
      if (ordinal !== undefined) jump({ bid, offset: 0 }, ordinal)
    },
    [jump, ordinals],
  )
  const goBack = () => {
    const last = back.at(-1)
    if (!last) return
    setBack((stack) => stack.slice(0, -1))
    arrive(chapterAt(last.ordinal), last.place, 'jump')
  }

  const aloud = useReadAloud({
    blocks,
    language: book.language ?? '',
    from: () => at.start,
    onSentence: (sentence) => {
      if (typeof document !== 'undefined') followSentence(sentence.bid, sentence.start)
    },
    onChapterEnd: () => {
      if (chapterIndex >= book.chapters.length - 1) return false
      arrive(chapterIndex + 1, 'start', 'turn')
      return true
    },
  })
  const atRef = useRef(at)
  atRef.current = at
  const followSentence = (bid: string, start: number) => {
    const ordinal = ordinals.get(bid) ?? 0
    const { reached, end } = atRef.current
    if (ordinal > reached || (bid === end.bid && start >= end.offset)) view.current?.go({ bid, offset: start }, 'turn')
  }

  // Taps

  const onTap = useCallback(
    (zone: Zone, target: HTMLElement) => {
      const noteRef = target.closest<HTMLElement>('[data-note]')?.dataset.note
      if (noteRef) {
        const source = all ?? blocks
        setNote(source?.find((b) => b.id === noteRef) ?? null)
        return true
      }
      const link = target.closest<HTMLElement>('[data-link]')?.dataset.link
      if (link) {
        jumpToBlock(link)
        return true
      }
      if (target.closest('a, button')) return false
      const identity = target.closest<HTMLElement>('[data-highlight]')?.dataset.highlight
      const item = identity && marks.highlights.find((h) => h.id === identity)
      if (item) {
        setEditing(item)
        return true
      }
      setFound(null)
      if (controls) setControls(false)
      else if (preferences.turn === 'scroll' || zone === 'middle') setControls(true)
      else if (zone === 'right') next()
      else previous()
      return true
    },
    [all, blocks, controls, jumpToBlock, marks.highlights, next, preferences.turn, previous],
  )
  useGestures(surface, { tap: onTap, swipe: (direction) => (direction === 'left' ? next() : previous()) }, preferences.turn !== 'scroll')

  // Keys

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.defaultPrevented || event.altKey || (event.target as HTMLElement).closest('input, textarea, select, [role="dialog"], [role="toolbar"]')) return
      if ((event.metaKey || event.ctrlKey) && event.key === 'f') {
        event.preventDefault()
        setPanel('search')
        return
      }
      if (event.metaKey || event.ctrlKey) return
      const onButton = (event.target as HTMLElement).closest('button, a')
      if (event.key === ' ' && onButton) return
      const actions: Record<string, () => void> = {
        ArrowRight: next, PageDown: next, ' ': event.shiftKey ? previous : next, ArrowLeft: previous, PageUp: previous,
        Escape: () => (selected ? clearSelection() : setControls((on) => !on)), m: () => setControls((on) => !on),
        t: () => setPanel('contents'), a: () => setPanel('type'), n: () => setPanel('notes'), '/': () => setPanel('search'), q: () => setPanel('ask'),
      }
      const action = actions[event.key]
      if (!action) return
      event.preventDefault()
      action()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [clearSelection, next, previous, selected])

  // Highlights, the spoken sentence and the search match, by block

  const decorations = useMemo(() => {
    const map = new Map<string, Decoration[]>()
    const add = (bid: string, item: Decoration) => map.set(bid, [...(map.get(bid) ?? []), item])
    for (const h of marks.highlights) {
      if (h.detached || !blocks?.length) continue
      const from = blocks.findIndex((b) => b.id === h.start_bid)
      const to = blocks.findIndex((b) => b.id === h.end_bid)
      if (from < 0 && to < 0) continue
      const [first, last] = [from < 0 ? 0 : from, to < 0 ? blocks.length - 1 : to]
      for (const block of blocks.slice(first, last + 1)) {
        add(block.id, {
          kind: 'highlight', id: h.id, colour: h.colour, noted: Boolean(h.note),
          start: block.id === h.start_bid ? (h.start_offset ?? 0) : 0,
          end: block.id === h.end_bid ? (h.end_offset ?? 0) : block.x.length,
        })
      }
    }
    if (aloud.current) add(aloud.current.bid, { kind: 'speaking', start: aloud.current.start, end: aloud.current.end })
    if (found) add(found.bid, { kind: 'found', start: found.start, end: found.end })
    return map
  }, [aloud.current, blocks, found, marks.highlights])

  const newHighlight = (colour: string, text = '') => {
    if (!selected) return null
    const item = marks.putHighlight({
      start_bid: selected.start.bid, start_offset: selected.start.offset, end_bid: selected.end.bid, end_offset: selected.end.offset,
      ordinal: ordinals.get(selected.start.bid) ?? 0, text: selected.text, colour, note: text,
    })
    setPreferences({ colour })
    clearSelection()
    return item
  }

  const pageMark = marks.bookmarks.find((b) => (b.ordinal ?? -1) >= at.ordinal && (b.ordinal ?? -1) <= at.reached && inPage(b, at))
  const toggleBookmark = () => {
    if (pageMark) marks.removeBookmark(pageMark.id!)
    else if (at.start.bid) {
      const text = blocks?.find((b) => b.id === at.start.bid)?.x ?? ''
      marks.addBookmark({ ...at.start, ordinal: at.ordinal, snippet: text.slice(at.start.offset, at.start.offset + 90).trim() || chapter.title || '' })
    }
  }

  if (error && !blocks) return <Notice onRetry={() => void retry()}>{errorText(error)}</Notice>

  const ViewType = preferences.turn === 'scroll' ? ScrollView : PagedView
  const open = (name: PanelName) => {
    setControls(false)
    setPanel(name)
  }
  return (
    <main className="fixed inset-0 bg-paper" aria-label={book.title}>
      <div ref={setSurface} className="absolute inset-0" style={{ touchAction: preferences.turn === 'scroll' ? 'pan-y' : 'manipulation' }}>
        {blocks ? (
          <ViewType
            ref={view} bookId={book.id} version={book.content_version!} blocks={blocks} decorations={decorations} frame={frame} type={type}
            arrival={arrival} turn={preferences.turn} language={book.language ?? ''} onShown={onShown}
            onNext={chapterIndex < book.chapters.length - 1 ? () => arrive(chapterIndex + 1, 'start', 'turn') : undefined}
            onPrevious={chapterIndex > 0 ? () => arrive(chapterIndex - 1, 'end', 'turn') : undefined}
          />
        ) : (
          <Waiting label="Opening" />
        )}
      </div>

      <Footer book={book} blocks={blocks} all={all} at={at} chapterEnd={chapter.end} />
      <Overlays />

      {controls && (
        <Controls
          book={book} ordinal={at.ordinal} onClose={() => void navigate('/')} onOpen={open} bookmarked={Boolean(pageMark)} onBookmark={toggleBookmark}
          chapterTitle={chapter.title ?? ''} onSeek={(ordinal) => jump({ bid: all?.[ordinal]?.id ?? '', offset: 0 }, ordinal)}
          speech={aloud.supported ? () => { setControls(false); aloud.start() } : undefined}
        />
      )}
      {aloud.state !== 'off' && (
        <div className="rise fixed inset-x-0 bottom-[calc(env(safe-area-inset-bottom)+12px)] z-30 flex justify-center">
          <div role="toolbar" aria-label="Read aloud" className="flex rounded-full border border-line bg-raised px-1">
            <IconButton label={aloud.state === 'on' ? 'Pause' : 'Continue'} onClick={aloud.toggle}>
              <Icon name={aloud.state === 'on' ? 'pause' : 'play'} />
            </IconButton>
            <IconButton label="Stop reading aloud" onClick={aloud.stop}>
              <Icon name="close" />
            </IconButton>
          </div>
        </div>
      )}
      {back.length > 0 && !selected && aloud.state === 'off' && (
        <div className="fixed bottom-[calc(env(safe-area-inset-bottom)+30px)] left-1/2 z-20 flex -translate-x-1/2 items-center rounded-full border border-line bg-raised text-sm">
          <Button onClick={goBack}>
            <Icon name="back" /> Back to where I was
          </Button>
          <IconButton label="Stay here" onClick={() => setBack([])}>
            <Icon name="close" />
          </IconButton>
        </div>
      )}
      {offerFurthest && !back.length && !controls && (
        <div className="rise fixed bottom-[calc(env(safe-area-inset-bottom)+30px)] left-1/2 z-20 flex -translate-x-1/2 items-center rounded-full border border-line bg-raised text-sm">
          <Button onClick={() => { setOfferFurthest(false); jump({ bid: book.position!.furthest_bid, offset: 0 }, book.position!.furthest) }}>Go to the furthest page read</Button>
          <IconButton label="Dismiss" onClick={() => setOfferFurthest(false)}>
            <Icon name="close" />
          </IconButton>
        </div>
      )}

      {selected && !editing && (
        <SelectionBar
          selected={selected} bookId={book.id} onClear={clearSelection} onHighlight={(colour) => newHighlight(colour)}
          onNote={() => setEditing(newHighlight(preferences.colour))}
          onAsk={() => { setQuestion(`About "${selected.text.trim().slice(0, 300)}": `); clearSelection(); setPanel('ask') }}
        />
      )}
      {editing && (
        <NoteEditor
          item={editing} onClose={() => setEditing(null)}
          onSave={(text, colour) => { marks.putHighlight({ ...editing, note: text, colour } as Parameters<typeof marks.putHighlight>[0]); setEditing(null) }}
          onRemove={() => { marks.removeHighlight(editing.id!); setEditing(null) }}
        />
      )}
      {note && (
        <Dialog title="Note" onClose={() => setNote(null)}>
          <p className="whitespace-pre-line font-serif text-lg leading-snug">{note.x}</p>
        </Dialog>
      )}

      {panel === 'type' && <AaPanel onClose={() => setPanel(null)} />}
      {panel === 'contents' && (
        <ContentsPanel
          book={book} ordinal={at.ordinal} furthest={furthest} bookmarks={marks.bookmarks} onJump={jump} onRemoveBookmark={marks.removeBookmark} onClose={() => setPanel(null)}
          onHideTitles={(hide_future_titles) => void editBook(book.id, { hide_future_titles }).then((data) => client.setQueryData(['book', book.id], data))}
        />
      )}
      {panel === 'search' && <SearchPanel book={book} onClose={() => setPanel(null)} onJump={(place, ordinal) => { setFound({ bid: place.bid, start: place.offset, end: place.offset + 1 }); jump(place, ordinal) }} />}
      {panel === 'notes' && <NotesPanel book={book} marks={marks} onJump={jump} onEdit={setEditing} onClose={() => setPanel(null)} />}
      {panel === 'overview' && <OverviewPanel title={chapter.title || 'This chapter'} pages={view.current?.overview() ?? []} current={view.current?.page() ?? 0} onClose={() => setPanel(null)} onPick={(place) => jump(place, ordinals.get(place.bid) ?? at.ordinal)} />}
      {panel === 'ask' && <AskPanel book={book} here={{ place: at.end, ordinal: at.reached, page: blocks?.find((b) => b.id === at.end.bid)?.p }} chapterTitle={chapter.title ?? ''} initial={question} onJump={jumpToBlock} onClose={() => { setPanel(null); setQuestion('') }} />}
    </main>
  )
}

function inPage(mark: { bid: string; offset?: number; ordinal?: number }, at: { start: Place; end: Place }): boolean {
  if (mark.bid === at.start.bid && (mark.offset ?? 0) < at.start.offset) return false
  return !(mark.bid === at.end.bid && (mark.offset ?? 0) >= at.end.offset && at.end.offset > 0)
}

export function Overlays() {
  const { warmth, dim } = usePreferences()
  return (
    <div aria-hidden="true" className="pointer-events-none">
      {warmth > 0 && <div className="fixed inset-0 z-[70] mix-blend-multiply" style={{ background: `rgb(255 ${Math.round(255 - warmth * 75)} ${Math.round(255 - warmth * 170)})` }} />}
      {dim > 0 && <div className="fixed inset-0 z-[70] bg-black" style={{ opacity: dim }} />}
    </div>
  )
}

export function Controls({ book, ordinal, chapterTitle, onClose, onOpen, onSeek, bookmarked, onBookmark, speech, original }: {
  book: BookDetail
  ordinal: number
  chapterTitle: string
  onClose: () => void
  onOpen: (panel: PanelName) => void
  onSeek: (ordinal: number) => void
  bookmarked: boolean
  onBookmark: () => void
  speech?: () => void
  original?: React.ReactNode
}) {
  const [seeking, setSeeking] = useState<number | null>(null)
  const last = Math.max(1, (book.block_count ?? 1) - 1)
  const commit = () => {
    if (seeking !== null) onSeek(seeking)
    setSeeking(null)
  }
  return (
    <>
      <header className="appear fixed inset-x-0 top-0 z-20 border-b border-line bg-raised px-1 pt-[env(safe-area-inset-top)]">
        <div className="flex h-14 items-center">
          <IconButton label="Library" onClick={onClose}>
            <Icon name="back" />
          </IconButton>
          <p className="min-w-0 flex-1 truncate px-1 font-serif text-lg max-sm:invisible">{book.title}</p>
          {!original && (
            <IconButton label="Search" onClick={() => onOpen('search')}>
              <Icon name="search" />
            </IconButton>
          )}
          {speech && (
            <IconButton label="Read aloud" onClick={speech}>
              <Icon name="speak" />
            </IconButton>
          )}
          <IconButton label={bookmarked ? 'Remove bookmark' : 'Bookmark this page'} aria-pressed={bookmarked} onClick={onBookmark}>
            <Icon name="bookmark" filled={bookmarked} />
          </IconButton>
          {original ?? (
            <IconButton label="Text and page" onClick={() => onOpen('type')}>
              <span className="font-serif text-xl">Aa</span>
            </IconButton>
          )}
        </div>
      </header>
      <footer className="appear fixed inset-x-0 bottom-0 z-20 border-t border-line bg-raised px-3 pb-[env(safe-area-inset-bottom)]">
        <div className="mx-auto flex max-w-3xl items-center gap-3 px-2 pt-1 text-sm text-soft">
          <span className="w-24 truncate sm:w-44">{chapterTitle}</span>
          <input
            type="range" aria-label="Place in the book" min={0} max={last} value={seeking ?? ordinal}
            onChange={(event) => setSeeking(Number(event.target.value))} onPointerUp={commit} onKeyUp={commit} onBlur={commit}
          />
          <span className="w-10 text-right tabular-nums">{Math.round(((seeking ?? ordinal) / last) * 100)}%</span>
        </div>
        <nav aria-label="Reading tools" className="mx-auto flex max-w-3xl justify-around">
          <Tool icon="list" label="Contents" onClick={() => onOpen('contents')} />
          {!original && <Tool icon="grid" label="Pages" onClick={() => onOpen('overview')} />}
          {!original && <Tool icon="note" label="Notes" onClick={() => onOpen('notes')} />}
          <Tool icon="ask" label="Ask" onClick={() => onOpen('ask')} />
        </nav>
      </footer>
    </>
  )
}

function Tool({ icon, label, onClick }: { icon: 'list' | 'grid' | 'note' | 'ask'; label: string; onClick: () => void }) {
  return (
    <button type="button" onClick={onClick} className="flex min-h-14 min-w-16 flex-col items-center justify-center text-xs text-soft hover:text-ink">
      <Icon name={icon} />
      {label}
    </button>
  )
}

function Footer({ book, blocks, all, at, chapterEnd }: { book: BookDetail; blocks: Block[] | undefined; all: Block[] | null; at: { ordinal: number; reached: number }; chapterEnd: number }) {
  const { footer } = usePreferences()
  const { data: pace } = useQuery({
    queryKey: ['pace'],
    staleTime: 10 * 60_000,
    queryFn: async () => {
      try {
        const { words_per_minute } = await api<{ words_per_minute: number | null }>('/api/stats')
        await keep('pace', words_per_minute)
        return words_per_minute
      } catch {
        return (await kept<number>('pace')) ?? null
      }
    },
  })
  const page = blocks?.find((b) => b.n >= at.ordinal && b.p)?.p
  const location = `Location ${at.ordinal + 1} of ${book.block_count}`
  const words = (from: Block[], after: number, until: number) => from.filter((b) => b.n > after && b.n <= until).reduce((sum, b) => sum + countWords(b.x), 0)
  const text = {
    page: page ? `Page ${book.page_labels[String(page)] ?? page}` : location,
    location,
    percent: `${Math.round((at.reached / Math.max(1, (book.block_count ?? 1) - 1)) * 100)}%`,
    'chapter-time': (() => {
      const left = blocks && minutesLeft(words(blocks, at.reached, chapterEnd), pace ?? null)
      return left ? `${left} left in chapter` : 'Time left appears after some reading'
    })(),
    'book-time': (() => {
      const total = all ? words(all, at.reached, book.block_count ?? 0) : (book.word_count ?? 0) * (1 - at.reached / Math.max(1, book.block_count ?? 1))
      const left = minutesLeft(total, pace ?? null)
      return left ? `${left} left in book` : 'Time left appears after some reading'
    })(),
    none: '',
  }[footer]
  const cycle = () => setPreferences({ footer: FOOTERS[(FOOTERS.indexOf(footer) + 1) % FOOTERS.length] })
  return (
    <button type="button" onClick={cycle} aria-label={`${text || 'Hidden'}. Change what is shown here`} className="fixed bottom-0 left-1/2 z-10 h-11 min-w-44 -translate-x-1/2 px-4 pb-[calc(env(safe-area-inset-bottom)*0.6)] text-xs tabular-nums text-soft" data-testid="footer">
      {text}
    </button>
  )
}

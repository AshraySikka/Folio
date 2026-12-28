import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { useNavigate } from 'react-router'
import * as pdfjs from 'pdfjs-dist/legacy/build/pdf.mjs'
import workerUrl from 'pdfjs-dist/legacy/build/pdf.worker.mjs?url'
import { Icon, IconButton, Notice, Waiting } from '../../components/ui'
import { errorText } from '../../lib/api'
import { originalFile } from '../../lib/books'
import { db } from '../../lib/db'
import { usePreferences } from '../../lib/preferences'
import type { Block, BookDetail } from '../../lib/types'
import { AskPanel } from '../ask/AskPanel'
import { useGestures } from './gestures'
import { ContentsPanel } from './panels'
import { Controls, Overlays } from './Reader'
import { Tracker } from './tracker'
import { useBookText, useMarks } from './useBookText'
import { useScreen } from './useScreen'

pdfjs.GlobalWorkerOptions.workerSrc = workerUrl

/** The PDF exactly as it was made, for papers, tables and textbooks. */
export default function OriginalPages({ book }: { book: BookDetail }) {
  const navigate = useNavigate()
  const { theme } = usePreferences()
  const { all } = useBookText(book.id, book.content_version)
  const marks = useMarks(book.id)
  const [pdf, setPdf] = useState<pdfjs.PDFDocumentProxy | null>(null)
  const [error, setError] = useState('')
  const [page, setPage] = useState<number | null>(null)
  const [zoom, setZoom] = useState(1)
  const [controls, setControls] = useState(false)
  const [panel, setPanel] = useState<'contents' | 'ask' | null>(null)
  const [back, setBack] = useState<number[]>([])
  const [surface, setSurface] = useState<HTMLDivElement | null>(null)
  const kind = useRef<'turn' | 'jump' | 'open'>('open')

  useEffect(() => {
    let live = true
    let task: pdfjs.PDFDocumentLoadingTask | undefined
    void (async () => {
      try {
        const source = await originalFile(book.id, false)
        const data = typeof source === 'string' ? { url: source } : { data: await source.arrayBuffer() }
        task = pdfjs.getDocument({ ...data, cMapUrl: '/pdf/cmaps/', standardFontDataUrl: '/pdf/standard_fonts/', wasmUrl: '/pdf/wasm/' })
        const loaded = await task.promise
        if (live) setPdf(loaded)
      } catch (problem) {
        if (live) setError(errorText(problem))
      }
    })()
    return () => {
      live = false
      void task?.destroy()
    }
  }, [book.id])

  const pages = useMemo(() => {
    const map = new Map<number, { first: Block; last: Block }>()
    for (const block of all ?? []) {
      if (!block.p) continue
      const entry = map.get(block.p)
      if (entry) entry.last = block
      else map.set(block.p, { first: block, last: block })
    }
    return map
  }, [all])
  const pageOf = useCallback((ordinal: number) => all?.find((b) => b.n >= ordinal && b.p)?.p ?? 1, [all])

  useEffect(() => {
    if (page !== null || !all) return
    void db().then(async (base) => {
      const here = await base.get('positions', book.id)
      const there = book.position
      const ordinal = here && (!there || here.at >= there.at) ? here.ordinal : there?.ordinal
      if (ordinal === undefined) kind.current = 'turn'
      setPage(ordinal === undefined ? 1 : pageOf(ordinal))
    })
  }, [all, book, page, pageOf])

  const tracker = useRef<Tracker | null>(null)
  useEffect(() => {
    tracker.current = new Tracker(book.id)
    return () => tracker.current?.stop()
  }, [book.id])

  // A page of pictures has no blocks of its own, so the nearest earlier page stands in.
  const blocksHere = useMemo(() => {
    for (let n = page ?? 1; n > 0; n--) if (pages.has(n)) return pages.get(n)!
    return undefined
  }, [page, pages])
  useEffect(() => {
    if (page === null || !blocksHere) return
    const { first, last } = blocksHere
    const text = all!.filter((b) => b.p === page).map((b) => b.x).join('\n')
    tracker.current?.show({ start: { bid: first.id, offset: 0 }, end: { bid: last.id, offset: last.x.length }, ordinal: first.n, reached: last.n, text }, kind.current)
  }, [all, blocksHere, page])

  const count = pdf?.numPages ?? book.page_count ?? 1
  const move = useCallback(
    (to: number, how: 'turn' | 'jump') => {
      kind.current = how
      setPage((old) => {
        if (how === 'jump' && old) setBack((stack) => [...stack.slice(-9), old])
        return Math.max(1, Math.min(count, to))
      })
    },
    [count],
  )
  const next = () => move((page ?? 1) + 1, 'turn')
  const previous = () => move((page ?? 1) - 1, 'turn')
  useGestures(
    surface,
    {
      tap: (zone) => {
        if (controls) setControls(false)
        else if (zone === 'middle' || zoom > 1) setControls(true)
        else if (zone === 'right') next()
        else previous()
        return true
      },
      swipe: (direction) => (direction === 'left' ? next() : previous()),
    },
    zoom === 1,
  )
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if ((event.target as HTMLElement).closest('input, textarea, [role="dialog"]')) return
      if (['ArrowRight', 'PageDown', ' '].includes(event.key)) next()
      else if (['ArrowLeft', 'PageUp'].includes(event.key)) previous()
      else if (event.key === 'Escape') setControls((on) => !on)
      else return
      event.preventDefault()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  })

  if (error) return <Notice>{error}</Notice>
  if (!pdf || page === null) return <Waiting label="Opening" />
  const ordinal = blocksHere?.first.n ?? 0
  const mark = marks.bookmarks.find((b) => b.bid === blocksHere?.first.id)
  const chapter = book.chapters.find((c) => c.start <= ordinal && ordinal <= c.end)
  const jumpTo = (target: number) => {
    setPanel(null)
    setControls(false)
    move(pageOf(target), 'jump')
  }
  return (
    <main className="fixed inset-0 bg-paper" aria-label={book.title}>
      <div ref={setSurface} className="absolute inset-0 overflow-auto" style={{ touchAction: zoom > 1 ? 'pan-x pan-y' : 'manipulation' }}>
        <PdfPage pdf={pdf} number={page} zoom={zoom} dark={theme === 'dark' || theme === 'black'} />
      </div>
      <p className="pointer-events-none fixed inset-x-0 bottom-[calc(env(safe-area-inset-bottom)*0.6)] pb-3 text-center text-xs tabular-nums text-soft" data-testid="footer">
        Page {book.page_labels[String(page)] ?? page}
      </p>
      <Overlays />
      {controls && (
        <Controls
          book={book} ordinal={ordinal} chapterTitle={chapter?.title ?? ''} bookmarked={Boolean(mark)} onClose={() => void navigate('/')} onSeek={jumpTo}
          onOpen={(name) => { setControls(false); setPanel(name as 'contents' | 'ask') }}
          onBookmark={() => {
            if (mark) marks.removeBookmark(mark.id!)
            else if (blocksHere) marks.addBookmark({ bid: blocksHere.first.id, offset: 0, ordinal, snippet: `Page ${page}` })
          }}
          original={
            <>
              <IconButton label="Zoom out" disabled={zoom <= 1} onClick={() => setZoom((z) => Math.max(1, z - 0.5))}>
                <Icon name="minus" />
              </IconButton>
              <IconButton label="Zoom in" disabled={zoom >= 4} onClick={() => setZoom((z) => Math.min(4, z + 0.5))}>
                <Icon name="plus" />
              </IconButton>
            </>
          }
        />
      )}
      {back.length > 0 && !controls && (
        <button
          type="button"
          className="fixed bottom-[calc(env(safe-area-inset-bottom)+36px)] left-1/2 flex min-h-11 -translate-x-1/2 items-center gap-1 rounded-full border border-line bg-raised px-4 text-sm"
          onClick={() => { kind.current = 'jump'; setPage(back.at(-1)!); setBack(back.slice(0, -1)) }}
        >
          <Icon name="back" /> Back to where I was
        </button>
      )}
      {panel === 'contents' && (
        <ContentsPanel book={book} ordinal={ordinal} furthest={book.position?.furthest ?? ordinal} bookmarks={marks.bookmarks} onRemoveBookmark={marks.removeBookmark} onHideTitles={() => undefined} onJump={(_, target) => jumpTo(target)} onClose={() => setPanel(null)} />
      )}
      {panel === 'ask' && blocksHere && (
        <AskPanel book={book} here={{ place: { bid: blocksHere.last.id, offset: blocksHere.last.x.length }, ordinal: blocksHere.last.n, page }} chapterTitle={chapter?.title ?? ''} initial="" onJump={(bid) => { const target = all?.find((b) => b.id === bid); if (target) jumpTo(target.n) }} onClose={() => setPanel(null)} />
      )}
    </main>
  )
}

function PdfPage({ pdf, number, zoom, dark }: { pdf: pdfjs.PDFDocumentProxy; number: number; zoom: number; dark: boolean }) {
  const canvas = useRef<HTMLCanvasElement>(null)
  const words = useRef<HTMLDivElement>(null)
  const screen = useScreen()
  const [size, setSize] = useState({ width: 0, height: 0, scale: 1 })
  useEffect(() => {
    let live = true
    let drawing: pdfjs.RenderTask | undefined
    let layer: pdfjs.TextLayer | undefined
    void (async () => {
      const page = await pdf.getPage(number)
      const natural = page.getViewport({ scale: 1 })
      const fit = Math.min((screen.width - 16) / natural.width, (screen.height - screen.insetTop - screen.insetBottom - 48) / natural.height)
      const viewport = page.getViewport({ scale: fit * zoom })
      if (!live || !canvas.current || !words.current) return
      // iPadOS refuses canvases over about 16 million pixels.
      const density = Math.min(window.devicePixelRatio || 1, Math.sqrt(15_000_000 / (viewport.width * viewport.height)))
      const target = document.createElement('canvas')
      target.width = Math.floor(viewport.width * density)
      target.height = Math.floor(viewport.height * density)
      drawing = page.render({ canvas: target, viewport, transform: [density, 0, 0, density, 0, 0] })
      await drawing.promise
      if (!live || !canvas.current) return
      canvas.current.width = target.width
      canvas.current.height = target.height
      canvas.current.getContext('2d')!.drawImage(target, 0, 0)
      canvas.current.dataset.page = String(number)
      setSize({ width: viewport.width, height: viewport.height, scale: viewport.scale })
      words.current.replaceChildren()
      layer = new pdfjs.TextLayer({ textContentSource: page.streamTextContent(), container: words.current, viewport })
      await layer.render()
    })().catch(() => undefined) // a page left before it finished drawing
    return () => {
      live = false
      drawing?.cancel()
      layer?.cancel()
    }
  }, [number, pdf, screen, zoom])
  return (
    <div className="flex min-h-full min-w-full items-center justify-center" style={{ paddingTop: screen.insetTop, paddingBottom: 34 }}>
      <div className="relative shrink-0" style={{ width: size.width, height: size.height, ['--scale-factor' as string]: size.scale, ['--total-scale-factor' as string]: size.scale }}>
        <canvas ref={canvas} data-testid="pdf-page" className="size-full" style={dark ? { filter: 'invert(0.88) hue-rotate(180deg)' } : { mixBlendMode: 'multiply' }} aria-label={`Page ${number}`} />
        <div ref={words} className="textLayer" />
      </div>
    </div>
  )
}

import { forwardRef, useCallback, useEffect, useImperativeHandle, useLayoutEffect, useMemo, useRef, useState, type CSSProperties } from 'react'
import type { Preferences } from '../../lib/preferences'
import type { Block, Place } from '../../lib/types'
import { Blocks } from './Blocks'
import { PageMap, ScrollMap, type Frame } from './pages'
import type { Decoration } from './text'

export type Kind = 'turn' | 'jump' | 'open'
export interface Arrival {
  to: Place | 'start' | 'end'
  kind: Kind
  key: number
}
export interface View {
  next: () => boolean
  previous: () => boolean
  go: (place: Place, kind: Kind) => void
  page: () => number
  count: () => number
  /** Opening words and start of each page in this chapter. */
  overview: () => { start: Place; text: string }[]
}
export interface ViewProps {
  bookId: string
  version: number
  blocks: Block[]
  decorations: Map<string, Decoration[]>
  frame: Frame
  type: CSSProperties
  arrival: Arrival
  turn: Preferences['turn']
  language: string
  onShown: (start: Place, end: Place, text: string, kind: Kind) => void
}

/** Lays out again when a font arrives, because every line may move. */
function useFontTick(): number {
  const [tick, setTick] = useState(0)
  useEffect(() => {
    const bump = () => setTick((n) => n + 1)
    document.fonts?.addEventListener?.('loadingdone', bump)
    return () => document.fonts?.removeEventListener?.('loadingdone', bump)
  }, [])
  return tick
}

export const PagedView = forwardRef<View, ViewProps>(function PagedView(props, ref) {
  const { blocks, frame, type, arrival, turn, onShown, language } = props
  const root = useRef<HTMLDivElement>(null)
  const map = useRef<PageMap | null>(null)
  const place = useRef<Place | null>(null)
  const [page, setPage] = useState(0)
  const pageNow = useRef(0)
  const [moving, setMoving] = useState(false)
  const fonts = useFontTick()
  const handled = useRef(-1)
  const shown = useRef(onShown)
  shown.current = onShown

  const settle = useCallback((target: number, kind: Kind, animate: boolean, keep?: Place) => {
    const pages = map.current
    if (!pages) return
    const next = Math.max(0, Math.min(pages.count - 1, target))
    pageNow.current = next
    setMoving(animate)
    setPage(next)
    const start = pages.startOf(next)
    const end = pages.endOf(next)
    if (!start || !end) return
    place.current = keep ?? start
    shown.current(start, end, pages.textBetween(start, end), kind)
  }, [])

  useLayoutEffect(() => {
    if (!root.current) return
    map.current = new PageMap(root.current, frame)
    if (handled.current !== arrival.key) {
      handled.current = arrival.key
      const { to, kind } = arrival
      const target = to === 'start' ? 0 : to === 'end' ? map.current.count - 1 : (map.current.pageOf(to) ?? 0)
      settle(target, kind, false, typeof to === 'object' ? to : undefined)
    } else if (place.current) {
      // Same words, new layout. The remembered place does not drift, however often this runs.
      settle(map.current.pageOf(place.current) ?? 0, 'open', false, place.current)
    }
  }, [blocks, frame, type, fonts, arrival, settle])

  useImperativeHandle(
    ref,
    () => ({
      next: () => {
        if (!map.current || pageNow.current >= map.current.count - 1) return false
        settle(pageNow.current + 1, 'turn', true)
        return true
      },
      previous: () => {
        if (pageNow.current <= 0) return false
        settle(pageNow.current - 1, 'turn', true)
        return true
      },
      go: (target, kind) => settle(map.current?.pageOf(target) ?? 0, kind, false, target),
      page: () => pageNow.current,
      count: () => map.current?.count ?? 1,
      overview: () => {
        const pages = map.current
        if (!pages) return []
        return Array.from({ length: pages.count }, (_, i) => {
          const [start, end] = [pages.startOf(i)!, pages.endOf(i)!]
          return { start, text: pages.textBetween(start, end).slice(0, 420) }
        })
      },
    }),
    [settle],
  )

  const style: CSSProperties = {
    ...type,
    position: 'absolute',
    left: frame.left,
    top: frame.top,
    width: frame.width,
    height: frame.height,
    columnWidth: frame.columnWidth,
    columnGap: frame.gap,
    columnFill: 'auto',
    transform: `translate3d(${-page * frame.step}px, 0, 0)`,
    transition: moving && turn === 'slide' ? 'transform 200ms var(--ease-out)' : 'none',
    ['--page-height' as string]: `${frame.height}px`,
  }
  const content = useMemo(
    () => <Blocks bookId={props.bookId} version={props.version} blocks={blocks} decorations={props.decorations} />,
    [props.bookId, props.version, blocks, props.decorations],
  )
  return (
    <div
      key={turn === 'fade' ? page : 'page'}
      className={`absolute inset-0 overflow-hidden ${turn === 'fade' && moving ? 'appear' : ''}`}
      // Dragging a selection past the edge must not scroll the columns.
      onScroll={(event) => (event.currentTarget.scrollLeft = 0)}
    >
      <div ref={root} className="reading" lang={language || 'en'} style={style} data-testid="page" data-page={page}>
        {content}
      </div>
    </div>
  )
})

export const ScrollView = forwardRef<View, ViewProps & { onNext?: () => void; onPrevious?: () => void }>(function ScrollView(props, ref) {
  const { blocks, frame, type, arrival, onShown, language } = props
  const scroller = useRef<HTMLDivElement>(null)
  const root = useRef<HTMLDivElement>(null)
  const place = useRef<Place | null>(null)
  const fonts = useFontTick()
  const handled = useRef(-1)
  const quiet = useRef(false)
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined)
  const shown = useRef(onShown)
  shown.current = onShown

  const report = useCallback((kind: Kind) => {
    if (!scroller.current || !root.current) return
    const seen = new ScrollMap(scroller.current, root.current).visible(20, 20)
    if (!seen) return
    if (kind === 'turn') place.current = seen.start
    const words = [...root.current.querySelectorAll<HTMLElement>('[data-bid]')]
    const from = words.findIndex((b) => b.dataset.bid === seen.start.bid)
    const to = words.findIndex((b) => b.dataset.bid === seen.end.bid)
    shown.current(seen.start, seen.end, words.slice(from, to + 1).map((b) => b.textContent).join('\n'), kind)
  }, [])

  const go = useCallback(
    (to: Place | 'start' | 'end', kind: Kind) => {
      const box = scroller.current
      if (!box || !root.current) return
      quiet.current = true
      if (to === 'start') box.scrollTop = 0
      else if (to === 'end') box.scrollTop = box.scrollHeight
      else {
        place.current = to
        box.scrollTop = Math.max(0, (new ScrollMap(box, root.current).topOf(to) ?? 0) - 40)
      }
      report(kind)
      requestAnimationFrame(() => requestAnimationFrame(() => (quiet.current = false)))
    },
    [report],
  )

  useLayoutEffect(() => {
    if (handled.current !== arrival.key) {
      handled.current = arrival.key
      go(arrival.to, arrival.kind)
    } else if (place.current) go(place.current, 'open')
  }, [blocks, frame, type, fonts, arrival, go])

  useEffect(() => () => clearTimeout(timer.current), [])

  const nudge = (direction: 1 | -1) => {
    const box = scroller.current
    if (!box) return false
    const end = direction > 0 ? box.scrollTop + box.clientHeight >= box.scrollHeight - 4 : box.scrollTop <= 4
    if (end) return false
    box.scrollBy({ top: direction * (box.clientHeight - 90), behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' })
    return true
  }
  useImperativeHandle(ref, () => ({
    next: () => nudge(1),
    previous: () => nudge(-1),
    go,
    page: () => Math.floor((scroller.current?.scrollTop ?? 0) / Math.max(1, scroller.current?.clientHeight ?? 1)),
    count: () => Math.max(1, Math.ceil((scroller.current?.scrollHeight ?? 1) / Math.max(1, scroller.current?.clientHeight ?? 1))),
    overview: () => blocks.filter((b) => b.x && b.t !== 'footnote').map((b) => ({ start: { bid: b.id, offset: 0 }, text: b.x.slice(0, 420) })),
  }))

  const onScroll = () => {
    if (quiet.current) return
    clearTimeout(timer.current)
    timer.current = setTimeout(() => report('turn'), 180)
  }
  const content = useMemo(
    () => <Blocks bookId={props.bookId} version={props.version} blocks={blocks} decorations={props.decorations} />,
    [props.bookId, props.version, blocks, props.decorations],
  )
  return (
    <div ref={scroller} onScroll={onScroll} className="absolute inset-0 overflow-y-auto" data-testid="scroller">
      <div style={{ width: Math.min(frame.width, Number.parseFloat(String(type.fontSize)) * 38), margin: '0 auto', padding: `${frame.top}px 0 ${frame.top + 40}px` }}>
        {props.onPrevious && (
          <button type="button" onClick={props.onPrevious} className="mb-6 min-h-11 w-full text-center text-sm text-soft">
            Previous chapter
          </button>
        )}
        <div ref={root} className="reading" lang={language || 'en'} style={{ ...type, ['--page-height' as string]: `${frame.height}px` }} data-testid="page">
          {content}
        </div>
        {props.onNext && (
          <button type="button" onClick={props.onNext} className="mt-10 min-h-11 w-full text-center text-sm text-soft">
            Next chapter
          </button>
        )}
      </div>
    </div>
  )
})

import { useCallback, useEffect, useMemo, useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { fetchBook, fetchChapter, fetchMarks, fetchText, savedText } from '../../lib/books'
import { record } from '../../lib/sync'
import { db } from '../../lib/db'
import type { Block, Bookmark, Chapter, Highlight } from '../../lib/types'

export function useBook(id: string) {
  return useQuery({ queryKey: ['book', id], queryFn: () => fetchBook(id), staleTime: 30_000 })
}

/** Whole book from this device if saved. Otherwise the open chapter first, then the rest. */
export function useBookText(id: string, version: number | undefined) {
  const [all, setAll] = useState<Block[] | null>(null)
  const [saved, setSaved] = useState(false)
  useEffect(() => {
    if (!version) return
    let live = true
    setAll(null)
    void savedText(id, version).then(async (blocks) => {
      if (live && blocks) setAll(blocks)
      if (live) setSaved(true)
      if (!blocks) {
        const fetched = await fetchText(id).catch(() => null)
        if (live && fetched) setAll(fetched)
      }
    })
    return () => {
      live = false
    }
  }, [id, version])
  return { all, checked: saved }
}

export function useChapterText(id: string, chapter: Chapter | undefined, version: number | undefined, all: Block[] | null, checked: boolean) {
  const query = useQuery({
    queryKey: ['chapter', id, version, chapter?.start, chapter?.end],
    queryFn: () => fetchChapter(id, chapter!),
    enabled: Boolean(chapter && version && checked && !all),
    staleTime: Infinity,
  })
  const blocks = useMemo(() => (all && chapter ? all.slice(chapter.start, chapter.end + 1) : query.data), [all, chapter, query.data])
  return { blocks, error: blocks ? null : query.error, retry: query.refetch }
}

export type NewHighlight = Pick<Highlight, 'start_bid' | 'start_offset' | 'end_bid' | 'end_offset' | 'ordinal' | 'text'>

/** Highlights and bookmarks. Changes show at once, are saved here, and are sent in the background. */
export function useMarks(id: string) {
  const client = useQueryClient()
  const key = useMemo(() => ['marks', id], [id])
  const { data } = useQuery({ queryKey: key, queryFn: () => fetchMarks(id), staleTime: Infinity })
  const highlights = data?.highlights ?? EMPTY_HIGHLIGHTS
  const bookmarks = data?.bookmarks ?? EMPTY_BOOKMARKS

  const change = useCallback(
    (edit: (marks: { highlights: Highlight[]; bookmarks: Bookmark[] }) => { highlights: Highlight[]; bookmarks: Bookmark[] }) => {
      const next = edit(client.getQueryData(key) ?? { highlights: [], bookmarks: [] })
      client.setQueryData(key, next)
      void db().then((base) => base.put('marks', { id, ...next }))
    },
    [client, id, key],
  )

  const putHighlight = useCallback(
    (item: NewHighlight & { colour: string; note?: string; id?: string }) => {
      const now = new Date().toISOString()
      const existing = item.id ? highlights.find((h) => h.id === item.id) : undefined
      const full = {
        source: 'folio', detached: false, created_at: now, ...existing, ...item,
        id: item.id ?? crypto.randomUUID(), note: item.note ?? existing?.note ?? '', updated_at: now,
      } as Highlight
      change((marks) => ({
        ...marks,
        highlights: [...marks.highlights.filter((h) => h.id !== full.id), full].sort((a, b) => (a.ordinal ?? 0) - (b.ordinal ?? 0) || (a.start_offset ?? 0) - (b.start_offset ?? 0)),
      }))
      const { id: identity, start_bid, start_offset, end_bid, end_offset, text, colour, note } = full
      void record('highlight.put', { id: identity, start_bid, start_offset, end_bid, end_offset, text, colour, note, base: existing?.updated_at ?? null }, id, now)
      return full
    },
    [change, highlights, id],
  )
  const removeHighlight = useCallback(
    (identity: string) => {
      change((marks) => ({ ...marks, highlights: marks.highlights.filter((h) => h.id !== identity) }))
      void record('highlight.delete', { id: identity }, id)
    },
    [change, id],
  )
  const addBookmark = useCallback(
    (mark: Pick<Bookmark, 'bid' | 'offset' | 'ordinal' | 'snippet'>) => {
      const full = { ...mark, id: crypto.randomUUID(), created_at: new Date().toISOString() } as Bookmark
      change((marks) => ({ ...marks, bookmarks: [...marks.bookmarks, full].sort((a, b) => (a.ordinal ?? 0) - (b.ordinal ?? 0)) }))
      void record('bookmark.put', { id: full.id, bid: full.bid, offset: full.offset, snippet: full.snippet }, id)
    },
    [change, id],
  )
  const removeBookmark = useCallback(
    (identity: string) => {
      change((marks) => ({ ...marks, bookmarks: marks.bookmarks.filter((b) => b.id !== identity) }))
      void record('bookmark.delete', { id: identity }, id)
    },
    [change, id],
  )
  return { highlights, bookmarks, putHighlight, removeHighlight, addBookmark, removeBookmark }
}

const EMPTY_HIGHLIGHTS: Highlight[] = []
const EMPTY_BOOKMARKS: Bookmark[] = []
export type Marks = ReturnType<typeof useMarks>

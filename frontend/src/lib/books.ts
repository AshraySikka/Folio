/** Books and their text: from this device when saved, from the server when not. */
import { api, ApiError, coverUrl, figureUrl, OfflineError } from './api'
import { db, forgetBook, keep, kept, orElse } from './db'
import { flush, hasWaitingMarks } from './sync'
import type { Block, Book, BookDetail, Bookmark, Chapter, Highlight } from './types'

/** Moves books read on this device since the server last heard from it to the front. */
export async function withLocalProgress(books: Book[]): Promise<Book[]> {
  const positions = new Map((await (await db()).getAll('positions')).map((p) => [p.book, p]))
  const newer = (book: Book) => {
    const here = positions.get(book.id)
    return here && Date.parse(here.at) > Date.parse(book.opened_at ?? '1970-01-01') + 5000 ? here : null
  }
  return books
    .map((book) => {
      const here = newer(book)
      if (!here) return book
      const progress = Math.min(1, here.reached / Math.max(1, (book.block_count ?? 1) - 1))
      return { ...book, progress, opened_at: here.at, reading_state: book.finished_at ? 'finished' : 'reading' }
    })
    .sort((a, b) => (b.opened_at ?? '').localeCompare(a.opened_at ?? ''))
}

export async function fetchLibrary(): Promise<Book[]> {
  try {
    // The last page turn may still be waiting to be sent.
    await orElse(flush(), undefined)
    const books = await api<Book[]>('/api/books')
    void orElse(keep('library', books), undefined)
    return await orElse(withLocalProgress(books), books)
  } catch (error) {
    const saved = await kept<Book[]>('library')
    if (error instanceof OfflineError && saved) return withLocalProgress(saved)
    throw error
  }
}

/** Keeps the copy on this device in step after an edit, so that it is right offline too. */
export async function saveDetail(detail: BookDetail): Promise<void> {
  const base = await db()
  const saved = await base.get('books', detail.id)
  await base.put('books', { id: detail.id, detail, downloaded: saved?.downloaded ?? false })
}

export async function editBook(id: string, body: Record<string, unknown>, part = ''): Promise<BookDetail> {
  const detail = await api<BookDetail>(`/api/books/${id}${part}`, { method: part ? 'POST' : 'PATCH', body })
  await orElse(saveDetail(detail), undefined)
  return detail
}

export async function fetchBook(id: string): Promise<BookDetail> {
  const saved = await orElse(db().then((base) => base.get('books', id)), undefined)
  try {
    const detail = await api<BookDetail>(`/api/books/${id}`)
    await orElse(saveDetail(detail), undefined)
    return detail
  } catch (error) {
    if (error instanceof OfflineError && saved) return saved.detail
    if (error instanceof ApiError && error.status === 404) await forgetBook(id)
    throw error
  }
}

export async function savedText(id: string, version: number): Promise<Block[] | null> {
  const saved = await (await db()).get('content', id)
  return saved && saved.version === version ? saved.blocks : null
}

export async function fetchText(id: string): Promise<Block[]> {
  const content = await api<{ content_version: number; blocks: Block[] }>(`/api/books/${id}/content`)
  await (await db()).put('content', { id, version: content.content_version, blocks: content.blocks })
  return content.blocks
}

export async function fetchChapter(id: string, chapter: Chapter): Promise<Block[]> {
  const content = await api<{ blocks: Block[] }>(`/api/books/${id}/content?start=${chapter.start}&end=${chapter.end}`)
  return content.blocks
}

export async function fetchMarks(id: string): Promise<{ highlights: Highlight[]; bookmarks: Bookmark[] }> {
  const base = await db()
  await flush()
  const mine = await base.get('marks', id)
  // Unsent changes would vanish if the server's older list replaced this one.
  if (mine && (await hasWaitingMarks(id))) return mine
  try {
    const marks = await api<{ highlights: Highlight[]; bookmarks: Bookmark[] }>(`/api/books/${id}/marks`)
    await base.put('marks', { id, ...marks })
    return marks
  } catch (error) {
    if (mine) return mine
    if (error instanceof OfflineError) return { highlights: [], bookmarks: [] }
    throw error
  }
}

/** Saves text, pictures and, for original pages, the PDF itself. */
export async function downloadBook(id: string, progress: (value: number) => void): Promise<void> {
  const detail = await fetchBook(id)
  const blocks = (await savedText(id, detail.content_version ?? 0)) ?? (await fetchText(id))
  await fetchMarks(id)
  const pictures = [coverUrl(detail), ...blocks.filter((b) => b.e?.asset).map((b) => figureUrl(id, detail.content_version ?? 0, String(b.e!.asset)))]
  const cache = await caches.open('pictures')
  for (const [i, url] of pictures.entries()) {
    if (!(await cache.match(url))) await cache.add(url)
    progress((i + 1) / (pictures.length + 1))
  }
  if (detail.mode === 'original') await originalFile(id, true)
  await (await db()).put('books', { id, detail, downloaded: true })
  progress(1)
}

export async function originalFile(id: string, save: boolean): Promise<Blob | string> {
  const base = await db()
  const saved = await base.get('files', id)
  if (saved) return saved.blob
  const { url } = await api<{ url: string }>(`/api/books/${id}/original`)
  if (!save) return url
  const reply = await fetch(url)
  if (!reply.ok) throw new Error('The file could not be downloaded.')
  const blob = await reply.blob()
  await base.put('files', { id, blob })
  return blob
}

export async function downloadedBooks(): Promise<Set<string>> {
  const rows = await (await db()).getAll('books')
  return new Set(rows.filter((row) => row.downloaded).map((row) => row.id))
}

export async function removeDownload(id: string): Promise<void> {
  const base = await db()
  const row = await base.get('books', id)
  if (row) await base.put('books', { ...row, downloaded: false })
  await base.delete('content', id)
  await base.delete('files', id)
}

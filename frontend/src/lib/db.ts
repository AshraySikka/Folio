import { openDB, type DBSchema, type IDBPDatabase } from 'idb'
import type { Block, BookDetail, Bookmark, Highlight, Place } from './types'

export interface Operation {
  id?: number
  op: string
  book?: string
  at: string
  data: Record<string, unknown>
}
export interface SavedPosition extends Place {
  book: string
  ordinal: number
  reached: number
  at: string
}

interface Schema extends DBSchema {
  books: { key: string; value: { id: string; detail: BookDetail; downloaded: boolean } }
  content: { key: string; value: { id: string; version: number; blocks: Block[] } }
  marks: { key: string; value: { id: string; highlights: Highlight[]; bookmarks: Bookmark[] } }
  positions: { key: string; value: SavedPosition }
  files: { key: string; value: { id: string; blob: Blob } }
  queue: { key: number; value: Operation }
  kept: { key: string; value: { key: string; value: unknown } }
}

let opening: Promise<IDBPDatabase<Schema>> | undefined

/**
 * WebKit sometimes never answers an open request, most often just after another page of the app
 * was closed. Waiting forever would freeze the library, so the request is given up and repeated.
 */
export function db(): Promise<IDBPDatabase<Schema>> {
  opening ??= attempt(4).catch((error: unknown) => {
    opening = undefined
    throw error
  })
  return opening
}

async function attempt(tries: number): Promise<IDBPDatabase<Schema>> {
  const request = connect()
  const late = new Promise<null>((resolve) => setTimeout(() => resolve(null), 1500))
  const base = await Promise.race([request, late])
  if (base) return base
  void request.then((stray) => stray.close()).catch(() => undefined)
  if (tries <= 1) throw new Error('Storage on this device is not answering. Close the app and open it again.')
  return attempt(tries - 1)
}

/** For work that should go ahead without storage when storage is not answering. */
export async function orElse<T>(work: Promise<T>, fallback: T): Promise<T> {
  return work.catch(() => fallback)
}

if (typeof window !== 'undefined') {
  window.addEventListener('pagehide', () => {
    void opening?.then((base) => base.close()).catch(() => undefined)
    opening = undefined
  })
}

function connect(): Promise<IDBPDatabase<Schema>> {
  return openDB<Schema>('folio', 1, {
    upgrade(base) {
      for (const name of ['books', 'content', 'marks', 'files'] as const) base.createObjectStore(name, { keyPath: 'id' })
      base.createObjectStore('positions', { keyPath: 'book' })
      base.createObjectStore('queue', { keyPath: 'id', autoIncrement: true })
      base.createObjectStore('kept', { keyPath: 'key' })
    },
    terminated() {
      // iPadOS closes databases of apps left in the background.
      opening = undefined
    },
  })
}

/** Small lists worth having offline, such as the library and the vocabulary. */
export async function keep(key: string, value: unknown): Promise<void> {
  await (await db()).put('kept', { key, value })
}

export async function kept<T>(key: string): Promise<T | undefined> {
  return (await (await db()).get('kept', key))?.value as T | undefined
}

export async function forgetBook(id: string): Promise<void> {
  const base = await db()
  await Promise.all((['books', 'content', 'marks', 'positions', 'files'] as const).map((store) => base.delete(store, id)))
}

export async function forgetEverything(): Promise<void> {
  const base = await db()
  await Promise.all([...base.objectStoreNames].map((store) => base.clear(store)))
  if ('caches' in window) await caches.delete('pictures')
}

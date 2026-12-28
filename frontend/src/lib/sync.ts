import { create } from 'zustand'
import { api, ApiError, OfflineError } from './api'
import { db, type Operation } from './db'

/** Every change goes through this queue, online or not, so there is one path to get right. */
export const useSyncStatus = create<{ waiting: number; online: boolean }>(() => ({
  waiting: 0,
  online: typeof navigator === 'undefined' || navigator.onLine,
}))

let timer: ReturnType<typeof setTimeout> | undefined
let sending: Promise<void> | undefined
let retryDelay = 5000
const BATCH = 200

export async function record(op: string, data: Record<string, unknown>, book?: string, at = new Date().toISOString()): Promise<void> {
  const base = await db()
  const operation: Operation = { op, book, at, data }
  const transaction = base.transaction('queue', 'readwrite')
  const last = await transaction.store.openCursor(null, 'prev')
  const merged = last && mergePositions(last.value, operation)
  if (last && merged) await last.update({ ...merged, id: last.value.id })
  else await transaction.store.add(operation)
  await transaction.done
  await countWaiting()
  schedule(op === 'position' ? 2500 : 200)
}

/** Whether changes to a book's highlights or bookmarks have not reached the server yet. */
export async function hasWaitingMarks(book: string): Promise<boolean> {
  const waiting = await (await db()).getAll('queue')
  return waiting.some((item) => item.book === book && /^(highlight|bookmark)\./.test(item.op))
}

/** Joins page turns that follow one another. A jump always stays separate. */
export function mergePositions(last: Operation, next: Operation): Operation | null {
  if (last.op !== 'position' || next.op !== 'position' || last.book !== next.book) return null
  if (last.data.kind !== 'turn' || next.data.kind !== 'turn') return null
  return {
    ...next,
    data: {
      ...next.data,
      from_bid: last.data.from_bid ?? last.data.bid,
      seconds: Number(last.data.seconds ?? 0) + Number(next.data.seconds ?? 0),
      words: Number(last.data.words ?? 0) + Number(next.data.words ?? 0),
    },
  }
}

function schedule(delay: number): void {
  clearTimeout(timer)
  timer = setTimeout(() => void flush(), delay)
}

export function flush(keepalive = false): Promise<void> {
  sending ??= send(keepalive).finally(() => {
    sending = undefined
  })
  return sending
}

async function send(keepalive: boolean): Promise<void> {
  const base = await db()
  while (true) {
    const waiting = await base.getAll('queue', null, BATCH)
    if (!waiting.length) break
    try {
      await api('/api/sync', {
        method: 'POST',
        keepalive,
        body: { operations: waiting.map(({ op, book, at, data }) => ({ op, book: book ?? null, at, data })) },
      })
    } catch (error) {
      if (error instanceof OfflineError || (error instanceof ApiError && (error.status >= 500 || error.status === 429))) {
        retryDelay = Math.min(retryDelay * 2, 120_000)
        schedule(retryDelay)
      }
      // Signed out: keep everything until the reader signs in again.
      await countWaiting()
      return
    }
    retryDelay = 5000
    const transaction = base.transaction('queue', 'readwrite')
    for (const sent of waiting) {
      const current = await transaction.store.get(sent.id!)
      // A position can be extended while it is being sent. That newer version stays queued.
      if (current?.at === sent.at) await transaction.store.delete(sent.id!)
    }
    await transaction.done
  }
  await countWaiting()
}

async function countWaiting(): Promise<void> {
  useSyncStatus.setState({ waiting: await (await db()).count('queue') })
}

export function startSync(): () => void {
  const online = () => {
    useSyncStatus.setState({ online: true })
    void flush()
  }
  const offline = () => useSyncStatus.setState({ online: false })
  const hidden = () => void (document.visibilityState === 'hidden' ? flush(true) : flush())
  window.addEventListener('online', online)
  window.addEventListener('offline', offline)
  document.addEventListener('visibilitychange', hidden)
  void flush()
  return () => {
    window.removeEventListener('online', online)
    window.removeEventListener('offline', offline)
    document.removeEventListener('visibilitychange', hidden)
  }
}

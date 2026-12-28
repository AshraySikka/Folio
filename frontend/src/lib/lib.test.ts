import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { gather } from '../features/ask/StorySoFar'
import { arrange } from '../features/library/Library'
import { fetchMarks } from './books'
import { db, forgetEverything } from './db'
import { lemmas, shardOf } from './dictionary'
import { flush, mergePositions, record, useSyncStatus } from './sync'
import type { Book } from './types'

const turn = (bid: string, extra = {}) => ({ op: 'position', book: 'b', at: '', data: { bid, reached_bid: bid, kind: 'turn', seconds: 10, words: 40, ...extra } })

describe('position merging', () => {
  it('joins turns and remembers where the run began', () => {
    const once = mergePositions(turn('1'), turn('2'))!
    const twice = mergePositions(once, turn('3'))!
    expect(twice.data).toMatchObject({ bid: '3', from_bid: '1', seconds: 30, words: 120 })
  })
  it('never hides a jump', () => {
    expect(mergePositions(turn('1'), turn('9', { kind: 'jump' }))).toBeNull()
    expect(mergePositions(turn('9', { kind: 'jump' }), turn('10'))).toBeNull()
    expect(mergePositions({ ...turn('1'), book: 'other' }, turn('2'))).toBeNull()
  })
})

describe('offline queue', () => {
  const sent: { op: string }[][] = []
  let online = true
  beforeEach(() => {
    sent.length = 0
    online = true
    vi.stubGlobal('fetch', async (url: string, init: RequestInit) => {
      if (!online) throw new TypeError('no connection')
      if (url === '/api/sync') sent.push(JSON.parse(String(init.body)).operations)
      return new Response('{"highlights": [], "bookmarks": [], "results": []}', { headers: { 'Content-Type': 'application/json' } })
    })
  })
  afterEach(async () => {
    await flush()
    await forgetEverything()
    vi.unstubAllGlobals()
  })

  it('keeps changes while offline and sends them in order later', async () => {
    online = false
    await record('highlight.put', { id: '1' }, 'b')
    await record('highlight.delete', { id: '1' }, 'b')
    await flush()
    expect(useSyncStatus.getState().waiting).toBe(2)
    online = true
    await flush()
    expect(sent.flat().map((o) => o.op)).toEqual(['highlight.put', 'highlight.delete'])
    expect(useSyncStatus.getState().waiting).toBe(0)
  })

  it('does not let an older server list replace unsent highlights', async () => {
    online = false
    const mine = [{ id: 'mine' }] as never
    await (await db()).put('marks', { id: 'b', highlights: mine, bookmarks: [] })
    await record('highlight.put', { id: 'mine' }, 'b')
    expect((await fetchMarks('b')).highlights).toEqual(mine)
    online = true
    expect((await fetchMarks('b')).highlights).toEqual([])
  })
})

describe('dictionary', () => {
  it('finds base forms', () => {
    expect(lemmas('stopped')).toContain('stop')
    expect(lemmas('hoping')).toContain('hope')
    expect(lemmas('cities')).toContain('city')
    expect(lemmas('went')).toContain('go')
    expect(lemmas('constructor')[0]).toBe('constructor')
  })
  it('files words by their first two letters', () => {
    expect(shardOf('Library')).toBe('li')
    expect(shardOf('a')).toBe('other')
  })
})

describe('library order', () => {
  const book = (title: string, author: string, extra = {}) => ({ title, author, reading_state: 'unread', tags: [], collections: [], created_at: '', ...extra }) as unknown as Book
  it('ignores articles and sorts authors by surname', () => {
    const books = [book('The Zoo', 'Ann Archer'), book('Apple', 'Bo Zed'), book('A Moon', 'Cy Lee', { tags: ['sea'] })]
    expect(arrange(books, 'all', '', 'title').map((b) => b.title)).toEqual(['Apple', 'A Moon', 'The Zoo'])
    expect(arrange(books, 'all', '', 'author').map((b) => b.title)).toEqual(['The Zoo', 'A Moon', 'Apple'])
    expect(arrange(books, 'all', 'sea', 'title')).toHaveLength(1)
  })
})

describe('people so far', () => {
  it('keeps the first and the latest note for each person', () => {
    const chapter = (about: string) => ({ start: 0, title: '', summary: '', characters: [{ name: 'Anna', about }] })
    expect(gather({ chapters: [chapter('A walker.'), chapter('Carries a letter.'), chapter('Waits.')] })).toEqual([['Anna', ['A walker.', 'Waits.']]])
  })
})

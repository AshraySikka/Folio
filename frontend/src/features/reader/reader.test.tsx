import { render } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import type { Block, BookDetail } from '../../lib/types'
import { Blocks } from './Blocks'
import { isSwipe, zoneAt } from './gestures'
import { frameFor } from './pages'
import { openingPlace } from './Reader'
import { firstSentence, sentencesOf } from './readAloud'
import { locate, offsetIn, readSelection, segments } from './text'
import { minutesLeft, sample } from './tracker'

const SCREENS = [[744, 1133], [820, 1180], [834, 1210], [1032, 1376], [390, 844]]

describe('text segments', () => {
  it('cuts overlapping marks and highlights without losing a letter', () => {
    const parts = segments('He said it twice.', [{ t: 'em', s: 3, e: 10 }], [{ start: 8, end: 16, kind: 'highlight' }])
    expect(parts.map((p) => p.text)).toEqual(['He ', 'said ', 'it', ' twice', '.'])
    expect(parts[2].marks).toHaveLength(1)
    expect(parts[2].decorations).toHaveLength(1)
  })
})

describe('blocks', () => {
  const blocks = [
    { id: 'a', n: 0, t: 'heading', x: 'One', e: { level: 1 } },
    { id: 'b', n: 1, t: 'paragraph', x: 'He said it.1 See more.', m: [{ t: 'em', s: 3, e: 7 }, { t: 'note', s: 11, e: 12, ref: 'n' }, { t: 'link', s: 13, e: 16, ref: 'a' }] },
    { id: 'v', n: 2, t: 'verse', x: 'line one\nline two' },
    { id: 'n', n: 3, t: 'footnote', x: 'The note.', e: { referenced: true } },
  ] as unknown as Block[]

  it('shows exactly the stored text, so offsets always agree', () => {
    const { container } = render(<Blocks bookId="x" version={1} blocks={blocks} decorations={new Map([['b', [{ start: 0, end: 9, kind: 'highlight', id: 'h', colour: 'sage' }]]])} />)
    for (const block of blocks.slice(0, 3)) {
      expect(container.querySelector(`[data-bid="${block.id}"]`)!.textContent).toBe(block.x)
    }
    expect(container.querySelector('[data-bid="n"]')).toBeNull()
    expect(container.querySelector('[data-note="n"]')).not.toBeNull()
    expect(container.querySelectorAll('mark.sage').length).toBeGreaterThan(0)
  })

  it('turns a selection into places and back', () => {
    const { container } = render(<Blocks bookId="x" version={1} blocks={blocks} decorations={new Map()} />)
    const paragraph = container.querySelector('[data-bid="b"]')!
    const [node, at] = locate(paragraph, 5)!
    expect(offsetIn(paragraph, node, at)).toBe(5)
    const range = document.createRange()
    range.setStart(node, at)
    const [endNode, endAt] = locate(container.querySelector('[data-bid="v"]')!, 8)!
    range.setEnd(endNode, endAt)
    Range.prototype.getBoundingClientRect ??= () => new DOMRect()
    getSelection()!.removeAllRanges()
    getSelection()!.addRange(range)
    const selected = readSelection(container)!
    expect(selected.start).toEqual({ bid: 'b', offset: 5 })
    expect(selected.end).toEqual({ bid: 'v', offset: 8 })
    expect(selected.text).toBe('id it.1 See more.\nline one')
  })
})

describe('page frame', () => {
  it.each(SCREENS.flatMap(([w, h]) => [[w, h], [h, w]]))('keeps neighbouring pages off a %i by %i screen', (width, height) => {
    for (const margin of [1, 2, 3] as const) {
      for (const columns of [1, 2] as const) {
        for (const size of [14, 20, 32]) {
          const frame = frameFor({ width, height, insetTop: 24, insetBottom: 20 }, size, margin, columns)
          const used = frame.columns * frame.columnWidth + (frame.columns - 1) * frame.gap
          expect(used).toBeLessThanOrEqual(frame.width)
          expect(frame.left).toBeGreaterThanOrEqual(20)
          expect(frame.top + frame.height).toBeLessThanOrEqual(height - 50)
          // The next page begins after the right hand edge, and the last one ends before the left.
          expect(frame.left + frame.step).toBeGreaterThanOrEqual(frame.columns === 1 ? width - frame.left - 1 : frame.left + frame.width)
          expect(frame.columns).toBe(columns === 2 && width > height && width >= 900 ? 2 : 1)
        }
      }
    }
  })
})

describe('gestures', () => {
  it('leaves the screen edge to the system', () => {
    expect(isSwipe(200, 5, 10, 820)).toBe(false)
    expect(isSwipe(-200, 5, 812, 820)).toBe(false)
    expect(isSwipe(200, 5, 300, 820)).toBe(true)
    expect(isSwipe(60, 80, 300, 820)).toBe(false)
  })
  it('splits the page into three', () => {
    expect([10, 400, 800].map((x) => zoneAt(x, 820))).toEqual(['left', 'middle', 'right'])
  })
})

describe('reading speed', () => {
  it('ignores pages flicked past or left open', () => {
    expect(sample(2, 300).words).toBe(0)
    expect(sample(3000, 300).words).toBe(0)
    expect(sample(60, 250)).toEqual({ seconds: 60, words: 250 })
  })
  it('says nothing until the pace is known', () => {
    expect(minutesLeft(5000, null)).toBeNull()
    expect(minutesLeft(5000, 250)).toBe('20 min')
    expect(minutesLeft(30000, 250)).toBe('2 h')
    expect(minutesLeft(31000, 250)).toBe('2 h 4 min')
  })
})

describe('opening place', () => {
  const book = {
    chapters: [{ start: 0, end: 4, kind: 'front' }, { start: 5, end: 90, kind: 'body' }],
    position: { bid: 'server', offset: 3, ordinal: 40, at: '2026-01-02T10:00:00Z', furthest: 60, furthest_bid: 'f' },
  } as unknown as BookDetail
  const local = (at: string) => ({ book: 'x', bid: 'local', offset: 0, ordinal: 10, reached: 11, at })
  it('takes the newer of this device and the account', () => {
    expect(openingPlace(book, local('2026-01-03T10:00:00.000Z')).ordinal).toBe(10)
    expect(openingPlace(book, local('2026-01-01T10:00:00.000Z')).ordinal).toBe(40)
  })
  it('starts a new book after its front matter', () => {
    expect(openingPlace({ ...book, position: null } as unknown as BookDetail, null)).toEqual({ place: 'start', ordinal: 5, fresh: true })
  })
})

describe('read aloud', () => {
  const blocks = [
    { id: 'a', n: 0, t: 'paragraph', x: 'First one. Second one? Third.' },
    { id: 'b', n: 1, t: 'break', x: '' },
    { id: 'c', n: 2, t: 'paragraph', x: 'Fourth.' },
  ] as Block[]
  it('keeps sentence positions', () => {
    const sentences = sentencesOf(blocks, 'en')
    expect(sentences.map((s) => blocks.find((b) => b.id === s.bid)!.x.slice(s.start, s.end))).toEqual(['First one.', 'Second one?', 'Third.', 'Fourth.'])
    expect(firstSentence(sentences, blocks, { bid: 'a', offset: 12 })).toBe(1)
    expect(firstSentence(sentences, blocks, { bid: 'b', offset: 0 })).toBe(3)
  })
})

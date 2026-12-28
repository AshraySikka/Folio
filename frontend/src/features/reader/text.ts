/** Between text offsets and the page. A block's DOM text always equals its stored text. */
import type { Mark, Place } from '../../lib/types'

export interface Decoration {
  start: number
  end: number
  kind: 'highlight' | 'speaking' | 'found'
  id?: string
  colour?: string
  noted?: boolean
}
export interface Segment {
  text: string
  marks: Mark[]
  decorations: Decoration[]
}

/** Cuts text at every edge so that overlapping marks and highlights still nest. */
export function segments(text: string, marks: Mark[] = [], decorations: Decoration[] = []): Segment[] {
  if (!marks.length && !decorations.length) return text ? [{ text, marks: [], decorations: [] }] : []
  const edges = new Set([0, text.length])
  const within = (n: number) => Math.max(0, Math.min(text.length, n))
  for (const mark of marks) edges.add(within(mark.s)).add(within(mark.e))
  for (const item of decorations) edges.add(within(item.start)).add(within(item.end))
  const points = [...edges].sort((a, b) => a - b)
  return points.slice(1).map((end, i) => {
    const start = points[i]
    return {
      text: text.slice(start, end),
      marks: marks.filter((m) => m.s <= start && m.e >= end),
      decorations: decorations.filter((d) => d.start <= start && d.end >= end),
    }
  })
}

export const textOf = (block: Element): HTMLElement | null =>
  block.matches('[data-text]') ? (block as HTMLElement) : block.querySelector<HTMLElement>('[data-text]')

/** The text node and position inside it for an offset in the block. */
export function locate(root: Node, offset: number): [Text, number] | null {
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT)
  let left = offset
  let last: Text | null = null
  while (walker.nextNode()) {
    const node = walker.currentNode as Text
    if (left < node.length) return [node, left]
    left -= node.length
    last = node
  }
  return last && left === 0 ? [last, last.length] : null
}

/** The offset in the block for a position in the DOM, as a selection reports it. */
export function offsetIn(root: Node, node: Node, nodeOffset: number): number {
  const range = document.createRange()
  range.selectNodeContents(root)
  range.setEnd(node, nodeOffset)
  return range.toString().length
}

export function charRect(root: Node, offset: number): DOMRect | null {
  const spot = locate(root, offset)
  if (!spot) return null
  const [node, at] = spot
  const range = document.createRange()
  const start = Math.min(at, Math.max(0, node.length - 1))
  range.setStart(node, start)
  range.setEnd(node, Math.min(node.length, start + 1))
  const rects = range.getClientRects()
  return rects.length ? rects[rects.length - 1] : range.getBoundingClientRect()
}

export interface Selected {
  start: Place
  end: Place
  text: string
  rect: DOMRect
}

/** Reads the current selection, or null when it is empty or outside the page. */
export function readSelection(surface: HTMLElement): Selected | null {
  const selection = window.getSelection()
  if (!selection || selection.isCollapsed || !selection.rangeCount) return null
  const range = selection.getRangeAt(0)
  if (!surface.contains(range.startContainer) || !surface.contains(range.endContainer)) return null
  const blocks = [...surface.querySelectorAll<HTMLElement>('[data-bid]')].filter((block) => {
    const text = textOf(block)
    return text && range.intersectsNode(text)
  })
  let start: Place | null = null
  let end: Place | null = null
  const parts: string[] = []
  for (const block of blocks) {
    const root = textOf(block)!
    const whole = root.textContent ?? ''
    const from = root.contains(range.startContainer) ? offsetIn(root, range.startContainer, range.startOffset) : 0
    const to = root.contains(range.endContainer) ? offsetIn(root, range.endContainer, range.endOffset) : whole.length
    if (to <= from) continue
    start ??= { bid: block.dataset.bid!, offset: from }
    end = { bid: block.dataset.bid!, offset: to }
    parts.push(whole.slice(from, to))
  }
  const text = parts.join('\n')
  if (!start || !end || !text.trim()) return null
  return { start, end, text, rect: range.getBoundingClientRect() }
}

export function countWords(text: string): number {
  return text.split(/\s+/).filter(Boolean).length
}

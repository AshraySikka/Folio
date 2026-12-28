/** Page measuring for CSS multi column layout. One column set, moved sideways. */
import type { Place } from '../../lib/types'
import { charRect, locate, textOf } from './text'

export interface Frame {
  width: number
  height: number
  columns: number
  columnWidth: number
  gap: number
  left: number
  top: number
  /** Distance from one page to the next. */
  step: number
}

interface Screen {
  width: number
  height: number
  insetTop: number
  insetBottom: number
}

const SIDE = { 1: 0.055, 2: 0.09, 3: 0.14 }

export function frameFor(screen: Screen, fontSize: number, margin: 1 | 2 | 3, wantColumns: 1 | 2): Frame {
  const landscape = screen.width > screen.height
  const columns = landscape && wantColumns === 2 && screen.width >= 900 ? 2 : 1
  const side = Math.max(22, screen.width * SIDE[margin])
  // A little wider than the outer margin, or punctuation from the last page peeks in.
  const middle = Math.max(36, side + 14)
  // Lines longer than about 38 em are hard to follow, so wide screens get wider margins.
  const widest = fontSize * 38 * columns + (columns - 1) * middle
  const width = Math.floor(Math.min(screen.width - 2 * side, widest))
  const top = Math.max(screen.insetTop + 16, screen.height * 0.055)
  const bottom = Math.max(screen.insetBottom + 34, screen.height * 0.06)
  const height = Math.floor(screen.height - top - bottom)
  const left = Math.floor((screen.width - width) / 2)
  // Inside one page the gap is the middle margin. The same gap separates pages, so with one
  // column it is made as wide as both side margins and the neighbours stay off screen.
  const gap = Math.ceil(columns === 1 ? screen.width - width : middle)
  const columnWidth = Math.floor((width - (columns - 1) * gap) / columns)
  return { width, height, columns, columnWidth, gap, left, top, step: columns * (columnWidth + gap) }
}

export class PageMap {
  readonly blocks: HTMLElement[]
  readonly count: number
  private readonly first: number[] = []
  private readonly last: number[] = []

  constructor(
    readonly root: HTMLElement,
    readonly frame: Frame,
  ) {
    this.blocks = [...root.querySelectorAll<HTMLElement>('[data-bid]')]
    for (const block of this.blocks) {
      const rects = block.getClientRects()
      this.first.push(rects.length ? this.pageAt(rects[0].left) : (this.last.at(-1) ?? 0))
      this.last.push(rects.length ? this.pageAt(rects[rects.length - 1].left) : (this.last.at(-1) ?? 0))
    }
    this.count = Math.max(1, (this.last.at(-1) ?? 0) + 1)
  }

  private pageAt(left: number): number {
    const origin = this.root.getBoundingClientRect().left
    return Math.max(0, Math.floor((left - origin + 2) / this.frame.step))
  }

  pageOf(place: Place): number | null {
    const index = this.blocks.findIndex((block) => block.dataset.bid === place.bid)
    if (index < 0) return null
    const text = textOf(this.blocks[index])
    if (!place.offset || !text || this.first[index] === this.last[index]) return this.first[index]
    const rect = charRect(text, place.offset)
    return rect ? this.pageAt(rect.left) : this.first[index]
  }

  /** First character shown on a page. */
  startOf(page: number): Place | null {
    const index = this.last.findIndex((last) => last >= page)
    if (index < 0) return null
    const block = this.blocks[index]
    if (this.first[index] >= page) return { bid: block.dataset.bid!, offset: 0 }
    return { bid: block.dataset.bid!, offset: this.offsetWhere(block, (at) => at >= page) }
  }

  /** Position just after the last character shown on a page. */
  endOf(page: number): Place | null {
    const index = this.first.findLastIndex((first) => first <= page)
    if (index < 0) return null
    const block = this.blocks[index]
    const length = textOf(block)?.textContent?.length ?? 0
    if (this.last[index] <= page) return { bid: block.dataset.bid!, offset: length }
    return { bid: block.dataset.bid!, offset: this.offsetWhere(block, (at) => at > page) }
  }

  private offsetWhere(block: HTMLElement, passed: (page: number) => boolean): number {
    const text = textOf(block)
    const length = text?.textContent?.length ?? 0
    if (!text) return 0
    let low = 0
    let high = length
    while (low < high) {
      const middle = (low + high) >> 1
      const rect = charRect(text, middle)
      if (rect && passed(this.pageAt(rect.left))) high = middle
      else low = middle + 1
    }
    return low
  }

  /** Text between two places, for word counts and page previews. */
  textBetween(start: Place, end: Place): string {
    const from = this.blocks.findIndex((b) => b.dataset.bid === start.bid)
    const to = this.blocks.findIndex((b) => b.dataset.bid === end.bid)
    if (from < 0 || to < from) return ''
    return this.blocks
      .slice(from, to + 1)
      .map((block, i, all) => {
        const text = textOf(block)?.textContent ?? ''
        return text.slice(i === 0 ? start.offset : 0, i === all.length - 1 ? end.offset : undefined)
      })
      .join('\n')
  }
}

/** The same questions for continuous scroll, answered from what is on screen. */
export class ScrollMap {
  constructor(
    readonly scroller: HTMLElement,
    readonly root: HTMLElement,
  ) {}

  private blocks(): HTMLElement[] {
    return [...this.root.querySelectorAll<HTMLElement>('[data-bid]')]
  }

  topOf(place: Place): number | null {
    const block = this.blocks().find((b) => b.dataset.bid === place.bid)
    if (!block) return null
    const text = textOf(block)
    const rect = place.offset && text && locate(text, place.offset) ? charRect(text, place.offset) : block.getBoundingClientRect()
    return rect ? rect.top - this.scroller.getBoundingClientRect().top + this.scroller.scrollTop : null
  }

  visible(topInset: number, bottomInset: number): { start: Place; end: Place } | null {
    const view = this.scroller.getBoundingClientRect()
    const top = view.top + topInset
    const bottom = view.bottom - bottomInset
    const shown = this.blocks().filter((block) => {
      const rect = block.getBoundingClientRect()
      return rect.bottom > top && rect.top < bottom
    })
    if (!shown.length) return null
    const search = (block: HTMLElement, passed: (rect: DOMRect) => boolean) => {
      const text = textOf(block)
      if (!text) return 0
      let low = 0
      let high = text.textContent?.length ?? 0
      while (low < high) {
        const middle = (low + high) >> 1
        const rect = charRect(text, middle)
        if (rect && passed(rect)) high = middle
        else low = middle + 1
      }
      return low
    }
    const [first, last] = [shown[0], shown[shown.length - 1]]
    return {
      start: { bid: first.dataset.bid!, offset: search(first, (rect) => rect.top >= top - 2) },
      end: { bid: last.dataset.bid!, offset: search(last, (rect) => rect.bottom > bottom + 2) },
    }
  }
}

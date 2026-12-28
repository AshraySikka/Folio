/** Where the reader is, how long each page took, and what to report. */
import { db } from '../../lib/db'
import { record } from '../../lib/sync'
import type { Place } from '../../lib/types'
import { countWords } from './text'

export interface Shown {
  start: Place
  end: Place
  ordinal: number
  reached: number
  text: string
}

const LONGEST = 300
const SHORTEST = 3

/** Only pages read at a believable pace say anything about speed. */
export function sample(seconds: number, words: number): { seconds: number; words: number } {
  const pace = (words / seconds) * 60
  const believable = seconds >= SHORTEST && seconds <= LONGEST && words >= 20 && pace >= 60 && pace <= 900
  return believable ? { seconds: Math.round(seconds), words } : { seconds: 0, words: 0 }
}

export class Tracker {
  private shown: Shown | null = null
  private since = 0
  private away = 0
  private hiddenAt = 0

  constructor(private readonly book: string) {
    document.addEventListener('visibilitychange', this.onVisibility)
  }

  stop(): void {
    document.removeEventListener('visibilitychange', this.onVisibility)
  }

  private readonly onVisibility = () => {
    if (document.visibilityState === 'hidden') this.hiddenAt = Date.now()
    else if (this.hiddenAt) this.away += Date.now() - this.hiddenAt
  }

  /** Called each time a page settles. */
  show(next: Shown, kind: 'turn' | 'jump' | 'open'): void {
    const same = this.shown?.start.bid === next.start.bid && this.shown.start.offset === next.start.offset
    if (same && this.shown?.reached === next.reached) return
    const left = this.shown
    const time = left && kind === 'turn' ? sample((Date.now() - this.since - this.away) / 1000, countWords(left.text)) : { seconds: 0, words: 0 }
    this.shown = next
    this.since = Date.now()
    this.away = 0
    void this.save(next)
    void record(
      'position',
      { bid: next.start.bid, offset: next.start.offset, reached_bid: next.end.bid, kind, ...time },
      this.book,
    )
  }

  private async save(shown: Shown): Promise<void> {
    await (await db()).put('positions', { book: this.book, ...shown.start, ordinal: shown.ordinal, reached: shown.reached, at: new Date().toISOString() })
  }
}

export function minutesLeft(words: number, pace: number | null): string | null {
  if (!pace) return null
  const minutes = Math.max(1, Math.round(words / pace))
  if (minutes < 60) return `${minutes} min`
  const hours = Math.floor(minutes / 60)
  return minutes % 60 ? `${hours} h ${minutes % 60} min` : `${hours} h`
}

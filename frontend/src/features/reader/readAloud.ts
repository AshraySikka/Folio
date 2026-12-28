/** Reads with the device's own voices, one sentence at a time so the current one can be marked. */
import { useCallback, useEffect, useRef, useState } from 'react'
import type { Block, Place } from '../../lib/types'

export interface Sentence {
  bid: string
  start: number
  end: number
  text: string
}

export function sentencesOf(blocks: Block[], language: string): Sentence[] {
  const splitter = new Intl.Segmenter(language || 'en', { granularity: 'sentence' })
  return blocks
    .filter((block) => block.x.trim() && block.t !== 'footnote' && block.t !== 'code')
    .flatMap((block) =>
      [...splitter.segment(block.x)]
        .filter((part) => /[\p{L}\p{N}]/u.test(part.segment))
        .map((part) => ({ bid: block.id, start: part.index, end: part.index + part.segment.trimEnd().length, text: part.segment.trim() })),
    )
}

export function firstSentence(sentences: Sentence[], blocks: Block[], from: Place): number {
  const order = new Map(blocks.map((block, i) => [block.id, i]))
  const at = order.get(from.bid) ?? 0
  const index = sentences.findIndex((s) => order.get(s.bid)! > at || (s.bid === from.bid && s.end > from.offset))
  return Math.max(0, index)
}

interface Options {
  blocks: Block[] | undefined
  language: string
  from: () => Place | null
  onSentence: (sentence: Sentence) => void
  /** Moves to the next chapter. False at the end of the book. */
  onChapterEnd: () => boolean
}

export function useReadAloud({ blocks, language, from, onSentence, onChapterEnd }: Options) {
  const [state, setState] = useState<'off' | 'on' | 'paused'>('off')
  const [current, setCurrent] = useState<Sentence | null>(null)
  const latest = useRef({ blocks, language, from, onSentence, onChapterEnd })
  latest.current = { blocks, language, from, onSentence, onChapterEnd }
  const run = useRef(0)
  const waitingForChapter = useRef(false)

  const speakFrom = useCallback((place: Place | null) => {
    const { blocks: text, language: spoken } = latest.current
    if (!text) return
    const sentences = sentencesOf(text, spoken)
    const mine = ++run.current
    speechSynthesis.cancel()
    const say = (index: number) => {
      if (mine !== run.current) return
      const sentence = sentences[index]
      if (!sentence) {
        waitingForChapter.current = latest.current.onChapterEnd()
        if (!waitingForChapter.current) stop()
        return
      }
      const speech = new SpeechSynthesisUtterance(sentence.text)
      if (spoken) speech.lang = spoken
      speech.onstart = () => {
        if (mine !== run.current) return
        setCurrent(sentence)
        latest.current.onSentence(sentence)
      }
      speech.onend = () => say(index + 1)
      speech.onerror = (event) => {
        if (mine === run.current && event.error !== 'interrupted' && event.error !== 'canceled') stop()
      }
      speechSynthesis.speak(speech)
    }
    say(place ? firstSentence(sentences, text, place) : 0)
  }, [])

  const stop = useCallback(() => {
    run.current++
    waitingForChapter.current = false
    speechSynthesis?.cancel()
    setCurrent(null)
    setState('off')
  }, [])

  // The next chapter's text has arrived.
  useEffect(() => {
    if (waitingForChapter.current && blocks) {
      waitingForChapter.current = false
      speakFrom(null)
    }
  }, [blocks, speakFrom])

  useEffect(() => () => void (typeof speechSynthesis !== 'undefined' && speechSynthesis.cancel()), [])

  return {
    supported: typeof speechSynthesis !== 'undefined',
    state,
    current,
    start: () => {
      setState('on')
      speakFrom(latest.current.from())
    },
    toggle: () => {
      if (state === 'on') {
        speechSynthesis.pause()
        setState('paused')
      } else {
        speechSynthesis.resume()
        setState('on')
      }
    },
    stop,
  }
}

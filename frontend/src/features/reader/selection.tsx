import { useEffect, useState } from 'react'
import { useMutation, useQuery } from '@tanstack/react-query'
import { Button, Dialog, inputLook, say } from '../../components/ui'
import { api, errorText } from '../../lib/api'
import { define } from '../../lib/dictionary'
import { setPreferences, usePreferences } from '../../lib/preferences'
import { record } from '../../lib/sync'
import type { Highlight } from '../../lib/types'
import { COLOURS } from './panels'
import { readSelection, type Selected } from './text'

/** Follows the selection once the finger has settled. */
export function useSelection(surface: HTMLElement | null): [Selected | null, () => void] {
  const [selected, setSelected] = useState<Selected | null>(null)
  useEffect(() => {
    if (!surface) return
    let timer: ReturnType<typeof setTimeout>
    const read = () => {
      clearTimeout(timer)
      timer = setTimeout(() => setSelected(readSelection(surface)), 220)
    }
    document.addEventListener('selectionchange', read)
    return () => {
      clearTimeout(timer)
      document.removeEventListener('selectionchange', read)
    }
  }, [surface])
  const clear = () => {
    window.getSelection()?.removeAllRanges()
    setSelected(null)
  }
  return [selected, clear]
}

interface BarProps {
  selected: Selected
  bookId: string
  onHighlight: (colour: string) => void
  onNote: () => void
  onAsk: () => void
  onClear: () => void
}

/** Sits at the far end of the screen from the selection, away from the iPad's own menu. */
export function SelectionBar({ selected, bookId, onHighlight, onNote, onAsk, onClear }: BarProps) {
  const [translating, setTranslating] = useState(false)
  const word = /^\S{1,40}$/.test(selected.text.trim()) ? selected.text.trim() : ''
  const low = selected.rect.bottom > window.innerHeight * 0.62
  const copy = async () => {
    await navigator.clipboard.writeText(selected.text)
    say('Copied')
    onClear()
  }
  return (
    <div
      role="toolbar"
      aria-label="Selection"
      // Keeps the selection while a button is pressed.
      onMouseDown={(event) => event.preventDefault()}
      className={`rise fixed inset-x-3 z-30 mx-auto max-w-xl rounded-2xl border border-line bg-raised p-2 ${low ? 'top-[calc(env(safe-area-inset-top)+10px)]' : 'bottom-[calc(env(safe-area-inset-bottom)+10px)]'}`}
    >
      {word && <WordCard word={word} context={selected.text} bookId={bookId} />}
      <div className="flex flex-wrap items-center">
        {Object.entries(COLOURS).map(([colour, label]) => (
          <button key={colour} type="button" aria-label={`Highlight ${label}`} onClick={() => onHighlight(colour)} className="grid size-11 place-items-center">
            <span className="size-7 rounded-full border border-line" style={{ background: `var(--${colour})` }} />
          </button>
        ))}
        <span className="mx-auto" />
        <Button onClick={onNote}>Note</Button>
        <Button onClick={() => void copy()}>Copy</Button>
        <Button onClick={() => setTranslating(true)}>Translate</Button>
        <Button onClick={onAsk}>Ask</Button>
      </div>
      {translating && <Translation text={selected.text} onClose={() => setTranslating(false)} />}
    </div>
  )
}

function WordCard({ word, bookId, context }: { word: string; bookId: string; context: string }) {
  const { data, isPending, error } = useQuery({ queryKey: ['define', word], queryFn: () => define(word), staleTime: Infinity, retry: false })
  const [added, setAdded] = useState('')
  if (isPending) return null
  const add = () => {
    const definition = data ? `${data.meanings[0].kind}: ${data.meanings[0].senses[0]}` : ''
    const sentence = surrounding(context)
    void record('word.put', { id: crypto.randomUUID(), word: data?.word ?? word.toLowerCase(), definition, context: sentence }, bookId)
    setAdded(word)
  }
  return (
    <div className="mb-1 border-b border-line px-3 pb-2 pt-1">
      <div className="flex items-baseline justify-between gap-4">
        <h3 className="font-serif text-xl">{data?.word ?? word}</h3>
        <button type="button" onClick={add} disabled={added === word} className="min-h-11 text-sm underline underline-offset-4 disabled:no-underline disabled:opacity-60">
          {added === word ? 'Added to words' : 'Add to words'}
        </button>
      </div>
      {error && <p className="text-sm text-soft">The dictionary has not been saved for offline use yet.</p>}
      {!error && !data && <p className="text-sm text-soft">No definition found.</p>}
      <dl className="max-h-44 overflow-y-auto">
        {data?.meanings.map((meaning) => (
          <div key={meaning.kind} className="mb-1.5">
            <dt className="text-sm italic text-soft">{meaning.kind}</dt>
            {meaning.senses.slice(0, 3).map((sense) => (
              <dd key={sense} className="leading-snug">
                {sense}
              </dd>
            ))}
          </div>
        ))}
      </dl>
    </div>
  )
}

/** The sentence around the selected word, for the vocabulary card. */
function surrounding(fallback: string): string {
  const node = window.getSelection()?.anchorNode
  const block = node?.parentElement?.closest('[data-text]')
  const text = block?.textContent ?? ''
  const at = text.indexOf(fallback.trim())
  if (at < 0) return ''
  const start = Math.max(text.lastIndexOf('. ', at) + 1, at - 200, 0)
  const stop = text.indexOf('. ', at)
  return text.slice(start, stop < 0 ? at + 200 : Math.min(stop + 1, at + 260)).trim()
}

function Translation({ text, onClose }: { text: string; onClose: () => void }) {
  const { language } = usePreferences()
  const { mutate, data, error, isPending } = useMutation({
    mutationFn: () => api<{ translation: string }>('/api/translate', { method: 'POST', body: { text: text.slice(0, 4000), language } }),
  })
  return (
    <Dialog title="Translate" onClose={onClose}>
      <form
        className="flex gap-2"
        onSubmit={(event) => {
          event.preventDefault()
          mutate()
        }}
      >
        <input aria-label="Language" className={inputLook} value={language} maxLength={40} onChange={(event) => setPreferences({ language: event.target.value })} />
        <Button type="submit" kind="solid" disabled={isPending || !language.trim()}>
          Translate
        </Button>
      </form>
      <p className="mt-2 text-sm text-soft">The passage is sent to Anthropic.</p>
      <div aria-live="polite" className="mt-4 whitespace-pre-line font-serif text-lg leading-snug">
        {isPending ? 'Translating' : error ? errorText(error) : data?.translation}
      </div>
    </Dialog>
  )
}

export function NoteEditor({ item, onSave, onRemove, onClose }: { item: Pick<Highlight, 'text' | 'note' | 'colour'>; onSave: (note: string, colour: string) => void; onRemove?: () => void; onClose: () => void }) {
  const [note, setNote] = useState(item.note ?? '')
  const [colour, setColour] = useState<string>(item.colour ?? 'sand')
  return (
    <Dialog title="Note" onClose={onClose}>
      <blockquote className="mb-4 line-clamp-4 border-l-2 border-line pl-3 font-serif text-soft">{item.text}</blockquote>
      <textarea autoFocus aria-label="Your note" rows={5} className={inputLook} value={note} onChange={(event) => setNote(event.target.value)} />
      <div className="mt-3 flex" role="radiogroup" aria-label="Colour">
        {Object.entries(COLOURS).map(([id, label]) => (
          <button key={id} type="button" role="radio" aria-checked={colour === id} aria-label={label} onClick={() => setColour(id)} className="grid size-11 place-items-center">
            <span className={`size-7 rounded-full border ${colour === id ? 'border-ink ring-1 ring-ink' : 'border-line'}`} style={{ background: `var(--${id})` }} />
          </button>
        ))}
      </div>
      <div className="mt-4 flex justify-end gap-2">
        {onRemove && (
          <Button className="mr-auto" onClick={onRemove}>
            Remove
          </Button>
        )}
        <Button onClick={onClose}>Cancel</Button>
        <Button kind="solid" onClick={() => onSave(note.trim(), colour)}>
          Save
        </Button>
      </div>
    </Dialog>
  )
}

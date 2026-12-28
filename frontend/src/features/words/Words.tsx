import { useMemo, useState } from 'react'
import { Link } from 'react-router'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Button, Icon, IconButton, Notice, Waiting } from '../../components/ui'
import { api, errorText, OfflineError } from '../../lib/api'
import { keep, kept } from '../../lib/db'
import { flush, record } from '../../lib/sync'
import type { Word } from '../../lib/types'

const KEY = ['words']

export default function Words() {
  const client = useQueryClient()
  const { data: words, error, refetch } = useQuery({
    queryKey: KEY,
    queryFn: async () => {
      await flush()
      try {
        const list = await api<Word[]>('/api/words')
        await keep('words', list)
        return list
      } catch (problem) {
        const saved = await kept<Word[]>('words')
        if (problem instanceof OfflineError && saved) return saved
        throw problem
      }
    },
  })
  const [deck, setDeck] = useState<Word[] | null>(null)
  const due = useMemo(() => words?.filter((w) => Date.parse(w.due_at) <= Date.now()) ?? [], [words])
  const remove = (word: Word) => {
    client.setQueryData<Word[]>(KEY, (old) => old?.filter((w) => w.id !== word.id))
    void record('word.delete', { id: word.id })
  }
  return (
    <main className="mx-auto max-w-2xl px-5 pb-24 pt-[calc(env(safe-area-inset-top)+12px)] sm:px-8">
      <Link to="/" className="-ml-2 inline-flex min-h-11 items-center gap-1 text-soft">
        <Icon name="back" /> Library
      </Link>
      <div className="mb-8 mt-4 flex items-center justify-between">
        <h1 className="font-serif text-3xl">Words</h1>
        {!deck && due.length > 0 && (
          <Button kind="solid" onClick={() => setDeck(due)}>
            Review {due.length}
          </Button>
        )}
      </div>
      {error && !words && <Notice onRetry={() => void refetch()}>{errorText(error)}</Notice>}
      {!words && !error && <Waiting />}
      {deck ? (
        <Review deck={deck} onDone={() => { setDeck(null); void client.invalidateQueries({ queryKey: KEY }) }} />
      ) : (
        <>
          {words?.length === 0 && <p className="leading-relaxed text-soft">Select a word while reading and choose Add to words. It will appear here with its meaning.</p>}
          <ul className="divide-y divide-line">
            {words?.map((word) => (
              <li key={word.id} className="flex items-start gap-3 py-4">
                <div className="flex-1">
                  <h2 className="font-serif text-xl">{word.word}</h2>
                  <p className="leading-snug">{word.definition || 'No definition saved.'}</p>
                  {word.context && <p className="mt-1.5 font-serif italic leading-snug text-soft">{word.context}</p>}
                  {word.book_title && <p className="mt-1 text-sm text-soft">{word.book_title}</p>}
                </div>
                <IconButton label={`Remove ${word.word}`} onClick={() => remove(word)}>
                  <Icon name="trash" />
                </IconButton>
              </li>
            ))}
          </ul>
        </>
      )}
    </main>
  )
}

function Review({ deck, onDone }: { deck: Word[]; onDone: () => void }) {
  const [at, setAt] = useState(0)
  const [shown, setShown] = useState(false)
  const card = deck[at]
  if (!card) {
    return (
      <div className="py-12 text-center">
        <p className="mb-5">That is all for now.</p>
        <Button kind="line" onClick={onDone}>
          Back to the list
        </Button>
      </div>
    )
  }
  const answer = (known: boolean) => {
    void record('word.review', { id: card.id, known })
    setShown(false)
    setAt(at + 1)
  }
  return (
    <section aria-label="Review" className="grid min-h-[50dvh] content-center gap-6 text-center">
      <p className="text-sm tabular-nums text-soft">
        {at + 1} of {deck.length}
      </p>
      <h2 className="font-serif text-4xl">{card.word}</h2>
      {card.context && <p className="font-serif text-lg italic leading-snug text-soft">{card.context}</p>}
      {shown ? (
        <>
          <p className="text-lg leading-snug">{card.definition || 'No definition saved.'}</p>
          <div className="flex justify-center gap-3">
            <Button kind="line" onClick={() => answer(false)}>
              Not yet
            </Button>
            <Button kind="solid" onClick={() => answer(true)}>
              I knew it
            </Button>
          </div>
        </>
      ) : (
        <Button kind="solid" className="justify-self-center" onClick={() => setShown(true)}>
          Show meaning
        </Button>
      )}
    </section>
  )
}

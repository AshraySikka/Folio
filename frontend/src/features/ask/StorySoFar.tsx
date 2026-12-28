import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Button, Notice, Waiting } from '../../components/ui'
import { api, errorText } from '../../lib/api'
import type { components } from '../../lib/schema'

type Notes = components['schemas']['Notes']

export function StorySoFar({ bookId }: { bookId: string }) {
  const client = useQueryClient()
  const url = `/api/books/${bookId}/ask/notes`
  const { data, error, refetch } = useQuery({
    queryKey: ['story', bookId],
    queryFn: () => api<Notes>(url),
    refetchInterval: (query) => (query.state.data?.working ? 2500 : false),
  })
  const make = useMutation({ mutationFn: () => api<Notes>(url, { method: 'POST' }), onSuccess: (notes) => client.setQueryData(['story', bookId], notes) })
  if (error) return <Notice onRetry={() => void refetch()}>{errorText(error)}</Notice>
  if (!data) return <Waiting />
  const people = gather(data)
  return (
    <div className="grid gap-6">
      {data.missing > 0 && (
        <div className="grid gap-2">
          <p className="text-soft">{data.working ? `Writing notes. ${data.missing} to go.` : 'Notes are made one chapter at a time, from the chapters you have read.'}</p>
          {!data.working && (
            <Button kind="line" disabled={make.isPending} onClick={() => make.mutate()}>
              {data.chapters.length ? 'Bring notes up to date' : 'Write notes'}
            </Button>
          )}
          {make.error && <p role="alert">{errorText(make.error)}</p>}
        </div>
      )}
      {data.missing === 0 && !data.chapters.length && <p className="text-soft">There is not enough read yet for notes.</p>}
      {people.length > 0 && (
        <section>
          <h3 className="mb-2 text-sm text-soft">People</h3>
          <dl className="divide-y divide-line border-y border-line">
            {people.map(([name, about]) => (
              <div key={name} className="py-2.5">
                <dt className="font-semibold">{name}</dt>
                <dd className="leading-snug">{about.join(' ')}</dd>
              </div>
            ))}
          </dl>
        </section>
      )}
      {data.chapters.map((chapter) => (
        <section key={chapter.start}>
          <h3 className="mb-1 text-sm text-soft">{chapter.title}</h3>
          <p className="font-serif text-lg leading-relaxed">{chapter.summary}</p>
        </section>
      ))}
    </div>
  )
}

/** One entry per person: how they first appeared, and the latest note about them. */
export function gather(notes: Pick<Notes, 'chapters'>): [string, string[]][] {
  const people = new Map<string, string[]>()
  for (const chapter of notes.chapters) {
    for (const { name, about } of chapter.characters) {
      const known = people.get(name)
      people.set(name, known ? [known[0], about] : [about])
    }
  }
  return [...people].map(([name, about]) => [name, [...new Set(about)]])
}

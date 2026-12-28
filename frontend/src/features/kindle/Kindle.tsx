import { useRef } from 'react'
import { Link } from 'react-router'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Button, Icon, Notice } from '../../components/ui'
import { api, errorText } from '../../lib/api'
import type { components } from '../../lib/schema'

type Clipping = components['schemas']['Clipping']
type Summary = components['schemas']['ImportSummary']

export default function Kindle() {
  const client = useQueryClient()
  const picker = useRef<HTMLInputElement>(null)
  const { data: clippings, error } = useQuery({ queryKey: ['clippings'], queryFn: () => api<Clipping[]>('/api/clippings') })
  const upload = useMutation({
    mutationFn: (file: File) => {
      const form = new FormData()
      form.append('file', file)
      return api<Summary>('/api/clippings', { method: 'POST', body: form })
    },
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: ['clippings'] })
      void client.invalidateQueries({ queryKey: ['marks'] })
    },
  })
  const waiting = clippings?.filter((c) => !c.placed) ?? []
  return (
    <main className="mx-auto max-w-2xl px-5 pb-24 pt-[calc(env(safe-area-inset-top)+12px)] leading-relaxed sm:px-8">
      <Link to="/" className="-ml-2 inline-flex min-h-11 items-center gap-1 text-soft">
        <Icon name="back" /> Library
      </Link>
      <h1 className="mb-3 mt-4 font-serif text-3xl">Import from Kindle</h1>
      <p className="mb-10 text-soft">Amazon offers no way for other apps to open your Kindle library, and most Kindle books are locked. These three routes work.</p>

      <Section title="Books sold without DRM">
        <p>
          Some publishers sell Kindle books without copy protection. For those, Amazon offers an EPUB or PDF download. On the Amazon site, open Manage Your Content and Devices, find the book, open its menu, and choose the download. Then add the file here.
        </p>
        <p className="mt-3">Many books will not have this option. Only the publisher can change that.</p>
      </Section>

      <Section title="Highlights and notes">
        <p>Connect a Kindle device to a computer with a cable. In its documents folder is a file named My Clippings.txt. Choose it here. Highlights are placed in books you have added, and the rest are listed below.</p>
        <input ref={picker} type="file" hidden accept=".txt,text/plain" onChange={(event) => { if (event.target.files?.[0]) upload.mutate(event.target.files[0]); event.target.value = '' }} data-testid="clippings" />
        <Button kind="solid" className="mt-4" disabled={upload.isPending} onClick={() => picker.current?.click()}>
          Choose My Clippings.txt
        </Button>
        <div role="status" className="mt-3">
          {upload.error && errorText(upload.error)}
          {upload.data && `Read ${upload.data.read} entries. ${upload.data.new} were new, ${upload.data.placed} were placed in your books, and ${upload.data.unmatched} are waiting for a match.`}
        </div>
      </Section>

      <Section title="Your own documents">
        <p>
          PDF and EPUB files you once sent to your Kindle can be added directly.{' '}
          <Link to="/" className="underline underline-offset-4">
            Go to your library
          </Link>{' '}
          and choose Add book.
        </p>
      </Section>

      {error && <Notice>{errorText(error)}</Notice>}
      {waiting.length > 0 && (
        <Section title="Waiting for a match">
          <p className="mb-4 text-soft">Add the book and these are placed the next time you open this page.</p>
          <ul className="divide-y divide-line border-y border-line">
            {waiting.map((item) => (
              <li key={item.id} className="py-3">
                <p className="font-serif">{item.text}</p>
                <p className="mt-1 text-sm text-soft">
                  {item.title}
                  {item.author && `, ${item.author}`}
                  {item.location && `, location ${item.location}`}
                  {item.book_id && '. The book is here, but these words were not found in it'}
                </p>
              </li>
            ))}
          </ul>
        </Section>
      )}
    </main>
  )
}

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="mb-10">
      <h2 className="mb-2 font-serif text-xl">{title}</h2>
      {children}
    </section>
  )
}

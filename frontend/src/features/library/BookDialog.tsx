import { useRef, useState } from 'react'
import { Link } from 'react-router'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { Button, Dialog, Field, inputLook, say, Toggle } from '../../components/ui'
import { api, errorText } from '../../lib/api'
import { downloadBook, editBook, removeDownload } from '../../lib/books'
import { forgetBook } from '../../lib/db'
import type { Book } from '../../lib/types'

const split = (text: string) => text.split(',').map((part) => part.trim()).filter(Boolean)

export function BookDialog({ book, saved, labels, onClose }: { book: Book; saved: boolean; labels: string[]; onClose: () => void }) {
  const client = useQueryClient()
  const [title, setTitle] = useState(book.title)
  const [author, setAuthor] = useState(book.author ?? '')
  const [collections, setCollections] = useState(book.collections.join(', '))
  const [tags, setTags] = useState(book.tags.join(', '))
  const [deleting, setDeleting] = useState(false)
  const [progress, setProgress] = useState<number | null>(null)
  const cover = useRef<HTMLInputElement>(null)
  const url = `/api/books/${book.id}`
  const refresh = () => {
    void client.invalidateQueries({ queryKey: ['library'] })
    void client.invalidateQueries({ queryKey: ['book', book.id] })
  }
  const patch = useMutation({ mutationFn: (body: Record<string, unknown>) => editBook(book.id, body), onSuccess: refresh })
  const setCover = useMutation({
    mutationFn: (file: File) => {
      const form = new FormData()
      form.append('file', file)
      return api(`${url}/cover`, { method: 'POST', body: form })
    },
    onSuccess: refresh,
  })
  const download = useMutation({
    mutationFn: () => (saved ? removeDownload(book.id) : downloadBook(book.id, setProgress)),
    onSuccess: () => client.invalidateQueries({ queryKey: ['downloaded'] }),
    onSettled: () => setProgress(null),
  })
  const reprocess = useMutation({
    mutationFn: () => api(`${url}/reprocess`, { method: 'POST' }),
    onSuccess: () => {
      say('Converting again. Your highlights will be carried over.')
      onClose()
      refresh()
    },
  })
  const remove = useMutation({
    mutationFn: async () => {
      await api(url, { method: 'DELETE' })
      await forgetBook(book.id)
    },
    onSuccess: () => {
      onClose()
      refresh()
    },
  })
  const error = patch.error ?? setCover.error ?? download.error ?? reprocess.error ?? remove.error
  const ready = book.status === 'ready'

  if (deleting) {
    return (
      <Dialog title="Delete this book" onClose={() => setDeleting(false)}>
        <p className="mb-5 leading-relaxed">{book.title} will be removed with its file, highlights, notes and questions. This cannot be undone.</p>
        {remove.error && <p role="alert">{errorText(remove.error)}</p>}
        <div className="flex justify-end gap-2">
          <Button onClick={() => setDeleting(false)}>Keep it</Button>
          <Button kind="solid" disabled={remove.isPending} onClick={() => remove.mutate()}>
            Delete
          </Button>
        </div>
      </Dialog>
    )
  }
  return (
    <Dialog title="Book details" onClose={onClose}>
      <form
        className="grid gap-4"
        onSubmit={async (event) => {
          event.preventDefault()
          await patch.mutateAsync({ title, author, collections: split(collections), tags: split(tags) })
          onClose()
        }}
      >
        <Field label="Title">{(id) => <input id={id} required maxLength={500} className={inputLook} value={title} onChange={(event) => setTitle(event.target.value)} />}</Field>
        <Field label="Author">{(id) => <input id={id} maxLength={500} className={inputLook} value={author} onChange={(event) => setAuthor(event.target.value)} />}</Field>
        <Field label="Collections" hint="Separate names with commas.">{(id) => <input id={id} list="labels" className={inputLook} value={collections} onChange={(event) => setCollections(event.target.value)} />}</Field>
        <Field label="Tags">{(id) => <input id={id} list="labels" className={inputLook} value={tags} onChange={(event) => setTags(event.target.value)} />}</Field>
        <datalist id="labels">
          {labels.map((name) => (
            <option key={name} value={name} />
          ))}
        </datalist>
        {ready && (
          <div className="divide-y divide-line border-y border-line">
            <Toggle label="Finished" checked={Boolean(book.finished_at)} onChange={(finished) => patch.mutate({ finished })} />
            <Toggle label="Avoid spoilers" hint="In Ask and in search. Turn off for books where it does not matter." checked={book.guard_on ?? true} onChange={(guard_on) => patch.mutate({ guard_on })} />
            {book.format === 'pdf' && <Toggle label="Original pages" hint="Shows the PDF as it was made, without text settings or highlights." checked={book.mode === 'original'} onChange={(on) => patch.mutate({ mode: on ? 'original' : 'text' })} />}
          </div>
        )}
        {error && <p role="alert">{errorText(error)}</p>}
        <div className="flex justify-end gap-2">
          <Button onClick={onClose}>Cancel</Button>
          <Button type="submit" kind="solid" disabled={patch.isPending}>
            Save
          </Button>
        </div>
      </form>
      <div className="mt-5 grid border-t border-line pt-2">
        {ready && (
          <>
            <Row onClick={() => download.mutate()} disabled={download.isPending}>
              {progress !== null ? `Downloading ${Math.round(progress * 100)}%` : saved ? 'Remove from this device' : 'Download to this device'}
            </Row>
            <a className="flex min-h-11 items-center" href={`${url}/epub`} download>
              Export as EPUB
            </a>
            <a className="flex min-h-11 items-center" href={`${url}/notes.md`} download={`${book.title}.md`}>
              Export notes as Markdown
            </a>
            <input ref={cover} type="file" hidden accept="image/jpeg,image/png,image/webp" onChange={(event) => event.target.files?.[0] && setCover.mutate(event.target.files[0])} />
            <Row onClick={() => cover.current?.click()} disabled={setCover.isPending}>
              Change cover
            </Row>
            <Link className="flex min-h-11 items-center" to={`/books/${book.id}/review`}>
              Edit chapters
            </Link>
            <Row onClick={() => reprocess.mutate()} disabled={reprocess.isPending}>
              Convert again
            </Row>
          </>
        )}
        <Row onClick={() => setDeleting(true)}>Delete</Row>
      </div>
    </Dialog>
  )
}

function Row(props: React.ButtonHTMLAttributes<HTMLButtonElement>) {
  return <button type="button" className="min-h-11 text-left disabled:opacity-50" {...props} />
}

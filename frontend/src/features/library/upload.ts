import { create } from 'zustand'
import { api, errorText, OfflineError } from '../../lib/api'

export interface Upload {
  key: string
  name: string
  progress: number
  error?: string
}

export const useUploads = create<{ uploads: Upload[] }>(() => ({ uploads: [] }))
const change = (key: string, edit: Partial<Upload>) =>
  useUploads.setState(({ uploads }) => ({ uploads: uploads.map((u) => (u.key === key ? { ...u, ...edit } : u)) }))
export const dismissUpload = (key: string) => useUploads.setState(({ uploads }) => ({ uploads: uploads.filter((u) => u.key !== key) }))

/** Straight to storage with a signed link. XMLHttpRequest because fetch cannot report progress. */
function send(url: string, file: File, type: string, progress: (value: number) => void): Promise<void> {
  return new Promise((resolve, reject) => {
    const request = new XMLHttpRequest()
    request.open('PUT', url)
    request.setRequestHeader('Content-Type', type)
    request.upload.onprogress = (event) => event.lengthComputable && progress(event.loaded / event.total)
    request.onload = () => (request.status < 300 ? resolve() : reject(new Error('Storage refused the file. Please try again.')))
    request.onerror = () => reject(new Error('The upload was interrupted. Please try again.'))
    request.send(file)
  })
}

export async function uploadBook(file: File, onReady: () => void): Promise<void> {
  const key = crypto.randomUUID()
  useUploads.setState(({ uploads }) => ({ uploads: [...uploads, { key, name: file.name, progress: 0 }] }))
  try {
    const ticket = await api<{ book_id: string; url: string; content_type: string }>('/api/uploads', { method: 'POST', body: { file_name: file.name, size: file.size } })
    await send(ticket.url, file, ticket.content_type, (progress) => change(key, { progress }))
    await api(`/api/books/${ticket.book_id}/uploaded`, { method: 'POST' })
    dismissUpload(key)
    onReady()
  } catch (error) {
    change(key, { error: error instanceof OfflineError ? 'You need a connection to add a book.' : errorText(error) })
  }
}

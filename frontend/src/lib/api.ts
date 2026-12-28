export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
    readonly code = '',
  ) {
    super(message)
  }
}

/** Thrown when there is no connection, so callers can fall back to saved data. */
export class OfflineError extends Error {
  constructor() {
    super('You are offline.')
  }
}

export function csrfToken(): string {
  return /(?:^|; )csrftoken=([^;]+)/.exec(document.cookie)?.[1] ?? ''
}

interface Options {
  method?: 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE'
  body?: unknown
  keepalive?: boolean
  signal?: AbortSignal
}

export async function request(path: string, options: Options = {}): Promise<Response> {
  const { method = 'GET', body, keepalive, signal } = options
  const headers: Record<string, string> = { Accept: 'application/json' }
  if (method !== 'GET') headers['X-CSRFToken'] = csrfToken()
  const isForm = body instanceof FormData
  if (body !== undefined && !isForm) headers['Content-Type'] = 'application/json'
  let response: Response
  try {
    response = await fetch(path, {
      method,
      headers,
      keepalive,
      signal,
      credentials: 'same-origin',
      body: body === undefined ? undefined : isForm ? body : JSON.stringify(body),
    })
  } catch (error) {
    if (signal?.aborted) throw error
    throw new OfflineError()
  }
  if (response.ok) return response
  // The host answers with these while the server is waking up.
  if ([502, 503, 504].includes(response.status) && !isJson(response)) throw new OfflineError()
  const data = isJson(response) ? await response.json().catch(() => ({})) : {}
  throw new ApiError(messageFrom(data), response.status, data.code ?? '')
}

function isJson(response: Response): boolean {
  return (response.headers.get('Content-Type') ?? '').includes('json')
}

function messageFrom(data: { message?: string; errors?: { message: string }[] }): string {
  return data.message ?? data.errors?.[0]?.message ?? 'Something went wrong. Please try again.'
}

export async function api<T>(path: string, options?: Options): Promise<T> {
  const response = await request(path, options)
  if (response.status === 204 || !isJson(response)) return undefined as T
  return (await response.json()) as T
}

export function errorText(error: unknown): string {
  return error instanceof Error ? error.message : 'Something went wrong. Please try again.'
}

export const coverUrl = (book: { id: string; cover_version: string }) => `/api/books/${book.id}/cover?v=${book.cover_version}`
export const figureUrl = (bookId: string, version: number, name: string) => `/api/books/${bookId}/figures/${name}?v=${version}`

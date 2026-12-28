import { env } from '@/lib/env'
import { supabase } from '@/lib/supabase'

type ApiMethod = 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE'

const requestTimeoutMs = 15_000

export class ApiError extends Error {
  readonly status: number | null
  readonly isNetworkError: boolean

  constructor(
    message: string,
    status: number | null,
    isNetworkError = false,
  ) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.isNetworkError = isNetworkError
  }
}

async function request<T>(
  method: ApiMethod,
  path: string,
  body?: unknown,
): Promise<T> {
  const { data, error } = await supabase.auth.getSession()
  if (error) {
    throw error
  }

  const accessToken = data.session?.access_token
  if (!accessToken) {
    throw new ApiError('No active Supabase session.', 401)
  }

  const headers = new Headers({ Authorization: `Bearer ${accessToken}` })
  if (body !== undefined) {
    headers.set('Content-Type', 'application/json')
  }

  let response: Response
  try {
    response = await fetch(new URL(path, `${env.apiBaseUrl}/`), {
      method,
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
      signal: AbortSignal.timeout(requestTimeoutMs),
    })
  } catch (error) {
    if (error instanceof TypeError) {
      throw new ApiError('Unable to reach the backend API.', null, true)
    }
    if (error instanceof DOMException && error.name === 'TimeoutError') {
      throw new ApiError('The backend request timed out.', null, true)
    }
    throw error
  }

  if (!response.ok) {
    throw new ApiError(
      `The backend returned an error (${response.status}).`,
      response.status,
    )
  }

  return (await response.json()) as T
}

export const api = {
  get: <T>(path: string) => request<T>('GET', path),
  post: <T>(path: string, body?: unknown) => request<T>('POST', path, body),
  put: <T>(path: string, body?: unknown) => request<T>('PUT', path, body),
  patch: <T>(path: string, body?: unknown) => request<T>('PATCH', path, body),
  delete: <T>(path: string, body?: unknown) => request<T>('DELETE', path, body),
}

import createClient from 'openapi-fetch'
import { ApiError, errorFromResponse, networkError, parseErrorBody } from './errors'
import type { paths } from './schema'

/** All requests go to `/api` (Vite proxies it to FastAPI and strips the prefix). */
export const API_BASE = import.meta.env.VITE_API_BASE ?? '/api'

/** Typed, path-aware client. Prefer the hooks in `src/api/hooks`; use `call()` to unwrap. */
/** Absolute URL for an API path. Absolute because Request/fetch outside a browser (tests) need it. */
export function absoluteUrl(path: string): string {
  const origin = globalThis.location?.origin ?? 'http://localhost'
  return new URL(`${API_BASE}${path}`, origin).toString()
}

export const api = createClient<paths>({
  baseUrl: absoluteUrl('').replace(/\/$/, ''),
  // Evaluate fetch lazily so tests (MSW) pick up the current global.
  fetch: (request: Request) => fetch(request),
})

interface FetchResult<T> {
  data?: T
  error?: unknown
  response: Response
}

/**
 * Await an openapi-fetch call and return its data, or throw an `ApiError`
 * (API envelope, FastAPI 422, or network failure). This is the only way hooks read results.
 */
export async function call<T>(promise: Promise<FetchResult<T>>): Promise<T> {
  let result: FetchResult<T>
  try {
    result = await promise
  } catch (cause) {
    if (cause instanceof ApiError) throw cause
    throw networkError(cause)
  }
  if (result.response.ok) return result.data as T
  // openapi-fetch already consumed and parsed the body into `result.error`.
  if (result.error !== undefined) throw parseErrorBody(result.response.status, result.error)
  throw await errorFromResponse(result.response)
}

/** Path + query string (no base), for rawFetch. Undefined query values are dropped. */
export function buildPath(
  path: string,
  query?: Record<string, string | number | undefined>,
): string {
  const qs = new URLSearchParams()
  for (const [k, v] of Object.entries(query ?? {})) if (v !== undefined) qs.set(k, String(v))
  const s = qs.toString()
  return `${path}${s ? `?${s}` : ''}`
}

/** Same-origin URL to an API path for `<a href download>` (goes through the Vite proxy). */
export function apiUrl(path: string, query?: Record<string, string | number | undefined>): string {
  return `${API_BASE}${buildPath(path, query)}`
}

/** Low-level fetch for non-JSON-envelope endpoints (reports, uploads). Throws ApiError. */
export async function rawFetch(path: string, init?: RequestInit): Promise<Response> {
  let response: Response
  try {
    response = await fetch(absoluteUrl(path), init)
  } catch (cause) {
    throw networkError(cause)
  }
  if (!response.ok) throw await errorFromResponse(response)
  return response
}

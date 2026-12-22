/**
 * API error model. The backend returns `{"error": {"code","message","details"}}` for domain
 * errors and FastAPI's `{"detail": [...]}` for 422 validation errors. Everything the UI sees is
 * an `ApiError`; network failures become status 0 with code API_UNREACHABLE / API_TIMEOUT.
 */
export class ApiError extends Error {
  readonly status: number
  readonly code: string
  readonly details: unknown

  constructor(status: number, code: string, message: string, details?: unknown) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.code = code
    this.details = details
  }

  get isNotFound() {
    return this.status === 404
  }
  get isNetwork() {
    return this.status === 0
  }
}

export function isApiError(e: unknown): e is ApiError {
  return e instanceof ApiError
}

function validationMessage(detail: unknown): string {
  if (!Array.isArray(detail)) return typeof detail === 'string' ? detail : 'Invalid request'
  const parts = detail.flatMap((item) => {
    if (!item || typeof item !== 'object') return []
    const { loc, msg } = item as { loc?: unknown[]; msg?: unknown }
    const where = (loc ?? []).filter((p) => p !== 'body').join('.')
    const text = typeof msg === 'string' ? msg : 'invalid value'
    return [where ? `${where}: ${text}` : text]
  })
  return parts.join('; ') || 'Invalid request'
}

/** Turn a status + decoded (or undefined) body into an ApiError. Never throws. */
export function parseErrorBody(status: number, body: unknown): ApiError {
  if (body && typeof body === 'object') {
    const b = body as Record<string, unknown>
    const err = b.error
    if (err && typeof err === 'object') {
      const e = err as Record<string, unknown>
      const code = typeof e.code === 'string' && e.code ? e.code : `HTTP_${status}`
      const message = typeof e.message === 'string' && e.message ? e.message : 'Request failed'
      return new ApiError(status, code, message, e.details)
    }
    if ('detail' in b) {
      const code = status === 422 ? 'validation_error' : `HTTP_${status}`
      return new ApiError(status, code, validationMessage(b.detail), b.detail)
    }
  }
  return new ApiError(status, `HTTP_${status}`, status >= 500 ? 'Server error' : 'Request failed')
}

/** Parse a failed fetch Response (body may be empty or not JSON). */
export async function errorFromResponse(response: Response): Promise<ApiError> {
  let body: unknown
  try {
    body = await response.clone().json()
  } catch {
    body = undefined
  }
  return parseErrorBody(response.status, body)
}

export function networkError(cause: unknown): ApiError {
  const aborted = cause instanceof DOMException && cause.name === 'TimeoutError'
  return aborted
    ? new ApiError(0, 'API_TIMEOUT', 'The API did not answer in time.')
    : new ApiError(0, 'API_UNREACHABLE', 'Cannot reach the API. Is it running?')
}

import { describe, expect, it } from 'vitest'
import { ApiError, errorFromResponse, networkError, parseErrorBody } from '@/api/errors'

describe('parseErrorBody', () => {
  it('parses the API error envelope', () => {
    const e = parseErrorBody(409, {
      error: { code: 'conflict', message: 'Already there', details: { a: 1 } },
    })
    expect(e).toBeInstanceOf(ApiError)
    expect(e.status).toBe(409)
    expect(e.code).toBe('conflict')
    expect(e.message).toBe('Already there')
    expect(e.details).toEqual({ a: 1 })
  })

  it('parses FastAPI 422 detail arrays into one readable message', () => {
    const e = parseErrorBody(422, {
      detail: [
        {
          loc: ['body', 'synthetic_patient_ref'],
          msg: 'String should match pattern',
          type: 'string_pattern_mismatch',
        },
        { loc: ['body', 'laterality'], msg: 'Field required' },
      ],
    })
    expect(e.code).toBe('validation_error')
    expect(e.message).toBe(
      'synthetic_patient_ref: String should match pattern; laterality: Field required',
    )
  })

  it('falls back to HTTP_<status> for unknown bodies and never throws', () => {
    expect(parseErrorBody(502, undefined).code).toBe('HTTP_502')
    expect(parseErrorBody(500, 'nope').message).toBe('Server error')
    expect(parseErrorBody(400, { error: { message: 'x' } }).code).toBe('HTTP_400')
    expect(parseErrorBody(400, { detail: 'plain string' }).message).toBe('plain string')
  })

  it('parses a failed Response, including non-JSON bodies', async () => {
    const ok = await errorFromResponse(
      new Response(JSON.stringify({ error: { code: 'not_found', message: 'Case not found.' } }), {
        status: 404,
      }),
    )
    expect(ok.isNotFound).toBe(true)
    expect(ok.code).toBe('not_found')
    const html = await errorFromResponse(new Response('<html>bad gateway</html>', { status: 502 }))
    expect(html.code).toBe('HTTP_502')
  })

  it('models network failures as status 0', () => {
    const e = networkError(new TypeError('Failed to fetch'))
    expect(e.isNetwork).toBe(true)
    expect(e.code).toBe('API_UNREACHABLE')
  })
})

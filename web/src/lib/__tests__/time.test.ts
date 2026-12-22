import { describe, expect, it } from 'vitest'
import { formatDate, formatRelative } from '@/lib/time'

describe('time', () => {
  const now = Date.parse('2026-12-22T12:00:00Z')
  it('formats relative times', () => {
    expect(formatRelative('2026-12-22T11:59:50Z', now)).toBe('just now')
    expect(formatRelative('2026-12-22T09:00:00Z', now)).toBe('3 hours ago')
    expect(formatRelative('2026-12-21T12:00:00Z', now)).toBe('yesterday')
    expect(formatRelative('garbage', now)).toBe('—')
  })
  it('formats API dates without time-zone shifting', () => {
    expect(formatDate('2026-11-03')).toBe('Nov 03, 2026')
    expect(formatDate(null)).toBe('—')
  })
})

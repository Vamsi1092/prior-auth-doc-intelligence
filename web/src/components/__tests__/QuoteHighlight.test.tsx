import { render } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { QuoteHighlight, resolveSpan } from '@/components/QuoteHighlight'

describe('QuoteHighlight', () => {
  const text = 'Pain for 8 weeks. Physical therapy completed.'

  it('marks exactly [start, end)', () => {
    const { container } = render(<QuoteHighlight text={text} start={9} end={16} />)
    const mark = container.querySelector('mark')!
    expect(mark.textContent).toContain('8 weeks')
    // text around the mark is untouched
    expect(container.textContent).toContain('Pain for ')
    expect(container.textContent).toContain('. Physical therapy completed.')
  })

  it('marks nothing when offsets are absent and no quote is given', () => {
    const { container } = render(<QuoteHighlight text={text} start={null} end={null} />)
    expect(container.querySelector('mark')).toBeNull()
    expect(container.textContent).toBe(text)
  })

  it('falls back to the quote when offsets are out of range', () => {
    const { container } = render(
      <QuoteHighlight text={text} start={5} end={9999} quote="Physical therapy" />,
    )
    expect(container.querySelector('mark')?.textContent).toContain('Physical therapy')
  })

  it('escapes HTML by construction (no markup is ever created from document text)', () => {
    const evil = 'Note: <img src=x onerror="alert(1)"> and <script>alert(2)</script> done'
    const start = evil.indexOf('<img')
    const end = evil.indexOf('>', start) + 1
    const { container } = render(<QuoteHighlight text={evil} start={start} end={end} />)
    expect(container.querySelector('img')).toBeNull()
    expect(container.querySelector('script')).toBeNull()
    expect(container.querySelector('mark')?.textContent).toContain('<img src=x onerror="alert(1)">')
    expect(container.innerHTML).toContain('&lt;script&gt;')
  })

  it('rejects invalid spans', () => {
    expect(resolveSpan('abc', 2, 2)).toBeNull()
    expect(resolveSpan('abc', -1, 2)).toBeNull()
    expect(resolveSpan('abc', 0, 4)).toBeNull()
    expect(resolveSpan('abc', 1.5, 2)).toBeNull()
    expect(resolveSpan('abc', 0, 3)).toEqual([0, 3])
  })
})

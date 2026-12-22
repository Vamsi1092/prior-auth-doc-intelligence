import { cn } from '@/lib/utils'

interface QuoteHighlightProps {
  /** Segment text exactly as returned by the API. */
  text: string
  /** Character offsets of the cited quote within `text` (API `char_start` / `char_end`). */
  start: number | null | undefined
  end: number | null | undefined
  /** Optional fallback: if offsets are missing/out of range, the first occurrence is marked. */
  quote?: string | null
  className?: string
}

/** Resolve the span to mark, or null. Exported for tests. */
export function resolveSpan(
  text: string,
  start: number | null | undefined,
  end: number | null | undefined,
  quote?: string | null,
): [number, number] | null {
  if (
    typeof start === 'number' &&
    typeof end === 'number' &&
    Number.isInteger(start) &&
    Number.isInteger(end) &&
    start >= 0 &&
    start < end &&
    end <= text.length
  ) {
    return [start, end]
  }
  if (quote) {
    const i = text.indexOf(quote)
    if (i >= 0) return [i, i + quote.length]
  }
  return null
}

/**
 * Renders segment text with a <mark> around [start, end). Output is React text nodes, so
 * document content is escaped by construction (no dangerouslySetInnerHTML anywhere).
 * Whitespace is preserved because clinical text is line-structured.
 */
export function QuoteHighlight({ text, start, end, quote, className }: QuoteHighlightProps) {
  const span = resolveSpan(text, start, end, quote)
  return (
    <p className={cn('text-[13px] leading-relaxed break-words whitespace-pre-wrap', className)}>
      {span ? (
        <>
          {text.slice(0, span[0])}
          <mark className="rounded-[3px] bg-amber-200/80 px-0.5 font-medium text-foreground ring-1 ring-amber-400/60 dark:bg-amber-400/25 dark:ring-amber-300/40">
            <span className="sr-only">Cited quote start: </span>
            {text.slice(span[0], span[1])}
            <span className="sr-only"> :end of cited quote</span>
          </mark>
          {text.slice(span[1])}
        </>
      ) : (
        text
      )}
    </p>
  )
}

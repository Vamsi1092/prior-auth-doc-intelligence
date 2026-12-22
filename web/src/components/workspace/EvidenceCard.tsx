import { AlertTriangle, FileText, PanelRightOpen } from 'lucide-react'
import { useDocumentSegments, type EvidenceOut, type FactOut } from '@/api'
import { QuoteHighlight, resolveSpan } from '@/components'
import { Button } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'
import { cn } from '@/lib/utils'
import { excerptAround } from './model'

const REL_STYLE: Record<EvidenceOut['relationship'], string> = {
  supports: 'border-l-tone-green-fg',
  contradicts: 'border-l-tone-red-fg',
  contextual: 'border-l-tone-slate-fg',
}

interface EvidenceCardProps {
  evidence: EvidenceOut
  fact?: FactOut
  onView: (e: EvidenceOut) => void
}

/** One cited piece of evidence: source, fact ref, the segment text with the quote highlighted. */
export function EvidenceCard({ evidence: e, fact, onView }: EvidenceCardProps) {
  const segments = useDocumentSegments(e.document_id ?? undefined)
  const segment = segments.data?.segments.find((s) => s.id === e.segment_id)
  const span = segment ? resolveSpan(segment.text, e.char_start, e.char_end, e.quote) : null
  const view = segment ? excerptAround(segment.text, span) : null
  const label = `${e.filename ?? 'Unknown document'}${e.page_number ? `, page ${e.page_number}` : ''}`
  const fuzzy = fact?.quote_match === 'fuzzy'

  return (
    <article
      aria-label={`Evidence from ${label}`}
      className={cn(
        'bg-card rounded-lg border border-l-[3px] shadow-xs',
        REL_STYLE[e.relationship],
      )}
    >
      <header className="flex flex-wrap items-center gap-x-3 gap-y-1 border-b px-3 py-2 text-xs">
        <span className="flex min-w-0 items-center gap-1.5 font-medium">
          <FileText className="text-muted-foreground size-3.5 shrink-0" aria-hidden="true" />
          <span className="truncate" title={e.filename ?? undefined}>
            {e.filename ?? 'Unknown document'}
          </span>
        </span>
        <span className="text-muted-foreground tabular">
          {e.page_number ? `Page ${e.page_number}` : 'No page (text file)'}
        </span>
        {e.ref && (
          <span
            className="bg-muted rounded px-1.5 py-0.5 font-mono font-medium"
            title="Fact reference"
          >
            {e.ref}
          </span>
        )}
        {fact && <span className="text-muted-foreground">{fact.fact_type.replace(/_/g, ' ')}</span>}
        <Button
          variant="ghost"
          size="xs"
          className="ml-auto"
          onClick={() => onView(e)}
          disabled={!e.document_id}
        >
          <PanelRightOpen /> View in document
        </Button>
      </header>
      <div className="space-y-2 px-3 py-2.5">
        {fuzzy && (
          <p className="text-tone-amber-fg flex items-center gap-1.5 text-xs font-medium">
            <AlertTriangle className="size-3.5" aria-hidden="true" />
            Fuzzy match: the quote differs slightly from the document text. Check it.
          </p>
        )}
        {segments.isLoading && e.document_id ? (
          <div role="status" aria-label="Loading document text" className="space-y-1.5">
            <Skeleton className="h-3.5 w-full" />
            <Skeleton className="h-3.5 w-2/3" />
          </div>
        ) : view ? (
          <div>
            {view.trimmedStart && <span className="text-muted-foreground text-xs">…</span>}
            <QuoteHighlight
              text={view.text}
              start={view.start}
              end={view.end}
              quote={e.quote}
              className="inline"
            />
            {view.trimmedEnd && <span className="text-muted-foreground text-xs"> …</span>}
          </div>
        ) : (
          <blockquote className="border-muted-foreground/30 border-l-2 pl-3 text-[13px] leading-relaxed break-words whitespace-pre-wrap">
            {e.quote}
          </blockquote>
        )}
      </div>
    </article>
  )
}

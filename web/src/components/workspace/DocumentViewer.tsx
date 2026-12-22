import { Fragment, useEffect, useMemo, useRef } from 'react'
import { FileX2, ShieldAlert } from 'lucide-react'
import { useDocumentSegments, type DocumentOut } from '@/api'
import { CopyableId, ErrorState, QuoteHighlight, StatusBadge } from '@/components'
import { Label } from '@/components/ui/label'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { Skeleton } from '@/components/ui/skeleton'
import { cn } from '@/lib/utils'
import { ERROR_CODE_TEXT, WARNING_TEXT, type DocWarning } from './completeness'
import { Sheet, SheetContent, SheetDescription, SheetTitle } from './Sheet'

export interface Citation {
  segmentId: string
  start: number | null
  end: number | null
  quote: string
  ref: string | null
}
export interface ViewerTarget {
  documentId: string
  /** Segment to scroll into view. */
  focusSegmentId?: string | null
  /** All cited spans of the selected finding in this document. */
  citations?: Citation[]
  /** Requirement key shown as context ("Cited by NI.5"). */
  citedBy?: string
}

interface DocumentViewerProps {
  open: boolean
  onOpenChange: (open: boolean) => void
  documents: DocumentOut[]
  target: ViewerTarget | null
  onTargetChange: (documentId: string) => void
  warnings: DocWarning[]
}

const formatBytes = (n: number) =>
  n < 1024
    ? `${n} B`
    : n < 1024 * 1024
      ? `${(n / 1024).toFixed(1)} KB`
      : `${(n / 1024 / 1024).toFixed(1)} MB`

function DocumentBody({ doc, target }: { doc: DocumentOut; target: ViewerTarget | null }) {
  const readable = doc.processing_status === 'processed'
  const seg = useDocumentSegments(readable ? doc.id : undefined)
  const focusRef = useRef<HTMLDivElement | null>(null)
  const citations = useMemo(() => {
    const m = new Map<string, Citation>()
    for (const c of target?.documentId === doc.id ? (target.citations ?? []) : [])
      m.set(c.segmentId, c)
    return m
  }, [target, doc.id])
  const focusId = target?.documentId === doc.id ? target.focusSegmentId : null

  // Scroll the cited segment into view once the text is there.
  useEffect(() => {
    if (seg.data && focusId) focusRef.current?.scrollIntoView({ block: 'center' })
  }, [seg.data, focusId])

  if (!readable) {
    return (
      <div
        role="alert"
        className="bg-tone-red-bg text-tone-red-fg border-tone-red-bd m-5 flex gap-3 rounded-lg border p-4 text-[13px]"
      >
        <FileX2 className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
        <div className="space-y-1">
          <p className="font-semibold">
            {doc.processing_status === 'pending'
              ? 'This document is still being processed'
              : 'This document could not be read'}
          </p>
          {doc.error_code && (
            <p>
              <span className="font-mono text-xs font-medium">{doc.error_code}</span>
              {ERROR_CODE_TEXT[doc.error_code] ? ` (${ERROR_CODE_TEXT[doc.error_code]})` : ''}
              {doc.error_detail ? `: ${doc.error_detail}` : ''}
            </p>
          )}
          <p className="opacity-90">
            No text was extracted, so nothing can be cited from it. Requirements that depend on
            missing evidence become &ldquo;Needs review&rdquo; instead of &ldquo;Not found&rdquo;.
          </p>
        </div>
      </div>
    )
  }
  if (seg.isLoading)
    return (
      <div role="status" aria-label="Loading document" className="space-y-3 p-5">
        {Array.from({ length: 6 }).map((_, i) => (
          <Skeleton key={i} className="h-4 w-full" />
        ))}
      </div>
    )
  if (seg.error)
    return (
      <ErrorState
        error={seg.error}
        title="Could not load the document"
        onRetry={() => void seg.refetch()}
      />
    )

  const segments = seg.data?.segments ?? []
  if (segments.length === 0)
    return (
      <p className="text-muted-foreground p-5 text-[13px]">This document has no extracted text.</p>
    )

  let lastPage: number | null | undefined = undefined
  return (
    <div className="space-y-0 px-5 py-4">
      {segments.map((s) => {
        const cite = citations.get(s.id)
        const isFocus = s.id === focusId
        const showPage = s.page_number !== lastPage && s.page_number != null
        lastPage = s.page_number
        return (
          <Fragment key={s.id}>
            {showPage && (
              <div
                role="separator"
                aria-label={`Page ${s.page_number}`}
                className="text-muted-foreground my-3 flex items-center gap-3 text-[11px] font-medium tracking-wide uppercase first:mt-0"
              >
                <span className="bg-border h-px flex-1" />
                Page {s.page_number}
                <span className="bg-border h-px flex-1" />
              </div>
            )}
            <div
              ref={isFocus ? focusRef : undefined}
              id={`segment-${s.id}`}
              aria-current={isFocus ? 'true' : undefined}
              className={cn(
                'relative -mx-2 rounded-md px-2 py-2',
                cite && 'bg-tone-amber-bg/40 ring-tone-amber-bd ring-1',
                isFocus && 'ring-2',
              )}
            >
              <div className="text-muted-foreground mb-0.5 flex items-center gap-2 text-[11px]">
                <span className="tabular font-mono">¶{s.ordinal + 1}</span>
                {s.section_label && <span className="font-medium">{s.section_label}</span>}
                {cite?.ref && (
                  <span className="bg-muted text-foreground rounded px-1.5 font-mono font-medium">
                    cited {cite.ref}
                  </span>
                )}
              </div>
              {cite ? (
                <QuoteHighlight
                  text={s.text}
                  start={cite.start}
                  end={cite.end}
                  quote={cite.quote}
                />
              ) : (
                <p className="text-[13px] leading-relaxed break-words whitespace-pre-wrap">
                  {s.text}
                </p>
              )}
            </div>
          </Fragment>
        )
      })}
    </div>
  )
}

/** Side sheet with the whole document, cited segments highlighted and the first one in view. */
export function DocumentViewer({
  open,
  onOpenChange,
  documents,
  target,
  onTargetChange,
  warnings,
}: DocumentViewerProps) {
  const doc = documents.find((d) => d.id === target?.documentId) ?? documents[0]
  const docWarnings = warnings.filter((w) => w.documentId === doc?.id)
  const extra = (doc?.warnings ?? []) as Record<string, unknown>[]

  return (
    <Sheet open={open} onOpenChange={onOpenChange}>
      <SheetContent aria-describedby="doc-viewer-desc">
        <header className="space-y-3 border-b px-5 py-4 pr-14">
          <div>
            <SheetTitle>Document viewer</SheetTitle>
            <SheetDescription id="doc-viewer-desc">
              {target?.citedBy
                ? `Showing the source text cited by ${target.citedBy}. Highlighted spans are verified quotes.`
                : 'Extracted text of the case documents, exactly as the analysis read it.'}
            </SheetDescription>
          </div>
          {doc ? (
            <>
              <div className="flex items-center gap-2">
                <Label htmlFor="doc-select" className="text-muted-foreground text-xs">
                  Document
                </Label>
                <Select value={doc.id} onValueChange={onTargetChange}>
                  <SelectTrigger id="doc-select" className="h-8 max-w-sm text-[13px]">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    {documents.map((d) => (
                      <SelectItem key={d.id} value={d.id}>
                        {d.original_filename}
                        {d.processing_status === 'failed' ? ' (unreadable)' : ''}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>
              <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5 text-xs">
                <StatusBadge kind="processing" value={doc.processing_status} />
                <span className="text-muted-foreground tabular">
                  {doc.page_count
                    ? `${doc.page_count} page${doc.page_count === 1 ? '' : 's'} · `
                    : ''}
                  {formatBytes(doc.size_bytes)} · {doc.media_type}
                </span>
                <span className="text-muted-foreground flex items-center gap-1">
                  SHA-256 <CopyableId value={doc.sha256} label="document hash" chars={10} />
                </span>
              </div>
              {(docWarnings.length > 0 || extra.length > 0) && (
                <ul className="bg-tone-blue-bg text-tone-blue-fg border-tone-blue-bd space-y-1 rounded-md border px-3 py-2 text-xs">
                  {docWarnings.map((w) => (
                    <li key={w.kind} className="flex items-start gap-2">
                      <ShieldAlert className="mt-0.5 size-3.5 shrink-0" aria-hidden="true" />
                      This document{' '}
                      {WARNING_TEXT[w.kind] ?? `raised a ${w.kind.replace(/_/g, ' ')} warning.`}
                    </li>
                  ))}
                  {docWarnings.length === 0 &&
                    extra.map((w, i) => (
                      <li key={i} className="flex items-start gap-2">
                        <ShieldAlert className="mt-0.5 size-3.5 shrink-0" aria-hidden="true" />
                        {typeof w.kind === 'string'
                          ? WARNING_TEXT[w.kind]
                            ? `This document ${WARNING_TEXT[w.kind]}`
                            : w.kind.replace(/_/g, ' ')
                          : JSON.stringify(w)}
                      </li>
                    ))}
                </ul>
              )}
            </>
          ) : null}
        </header>
        <div className="min-h-0 flex-1 overflow-y-auto">
          {doc ? (
            <DocumentBody key={doc.id} doc={doc} target={target} />
          ) : (
            <p className="text-muted-foreground p-5 text-[13px]">No documents uploaded yet.</p>
          )}
        </div>
      </SheetContent>
    </Sheet>
  )
}

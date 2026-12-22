import { useRef, useState } from 'react'
import {
  AlertTriangle,
  FileText,
  FileType2,
  Info,
  Loader2,
  RotateCw,
  ShieldAlert,
  UploadCloud,
} from 'lucide-react'
import type { DocumentOut } from '@/api'
import { StatusBadge } from '@/components/StatusBadge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table'
import { TONE_CLASSES } from '@/lib/status'
import { cn } from '@/lib/utils'
import {
  formatBytes,
  isFailedOutcome,
  outcomeChip,
  UPLOAD_ERROR_INFO,
  type UploadItem,
} from './model'

interface Props {
  items: UploadItem[]
  documents: DocumentOut[] | undefined
  onAddFiles: (files: File[]) => void
  onRetry: (id: string) => void
  onRemove: (id: string) => void
}

const ACCEPT = '.pdf,.txt,application/pdf,text/plain'

export function DocumentsStep({ items, documents, onAddFiles, onRetry, onRemove }: Props) {
  const inputRef = useRef<HTMLInputElement>(null)
  const [dragging, setDragging] = useState(false)

  const finished = items.filter((i) => i.state === 'done' && i.outcome)
  const processed = finished.filter(
    (i) => i.outcome!.outcome === 'accepted' && i.outcome!.processing_status === 'processed',
  ).length
  const failed = finished.filter((i) => isFailedOutcome(i.outcome!)).length
  const duplicates = finished.filter((i) => i.outcome!.outcome === 'duplicate').length
  const inFlight = items.some((i) => i.state === 'queued' || i.state === 'uploading')

  const pick = (list: FileList | null) => {
    if (list && list.length) onAddFiles(Array.from(list))
    if (inputRef.current) inputRef.current.value = ''
  }

  return (
    <div className="space-y-4">
      <Card>
        <CardHeader>
          <CardTitle className="text-base">Documents</CardTitle>
          <CardDescription>
            Upload the clinical notes and reports for this request. You can add more files at any
            time.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <div
            onDragEnter={(e) => {
              e.preventDefault()
              setDragging(true)
            }}
            onDragOver={(e) => {
              e.preventDefault()
              setDragging(true)
            }}
            onDragLeave={(e) => {
              if (!e.currentTarget.contains(e.relatedTarget as Node)) setDragging(false)
            }}
            onDrop={(e) => {
              e.preventDefault()
              setDragging(false)
              pick(e.dataTransfer.files)
            }}
            data-dragging={dragging}
            className={cn(
              'flex items-center justify-center rounded-xl border-2 border-dashed text-center transition-colors',
              items.length > 0
                ? 'flex-row flex-wrap gap-x-4 gap-y-2 px-5 py-4'
                : 'flex-col gap-3 px-6 py-10',
              dragging ? 'border-primary bg-accent/70' : 'bg-muted/30 hover:bg-muted/50',
            )}
          >
            <div className="bg-accent text-primary flex size-11 shrink-0 items-center justify-center rounded-full">
              <UploadCloud className="size-5" aria-hidden="true" />
            </div>
            <div className="space-y-1">
              <p className="text-sm font-semibold">Drag and drop files here</p>
              <p className="text-muted-foreground text-[13px]">
                PDF or plain text (.txt, UTF-8). Up to 10 files per case, 10 MB each.
              </p>
            </div>
            <input
              ref={inputRef}
              id="intake-files"
              type="file"
              multiple
              accept={ACCEPT}
              className="sr-only"
              tabIndex={-1}
              aria-label="Choose documents to upload"
              onChange={(e) => pick(e.target.files)}
            />
            <Button type="button" variant="outline" onClick={() => inputRef.current?.click()}>
              <FileText /> Choose files
            </Button>
            {items.length === 0 && (
              <p className="text-muted-foreground text-xs">
                Text inside documents is treated strictly as data, never as instructions.
              </p>
            )}
          </div>
        </CardContent>
      </Card>

      {items.length > 0 && (
        <Card>
          <CardHeader className="flex-row flex-wrap items-center justify-between gap-2">
            <div className="space-y-1">
              <CardTitle>Upload results</CardTitle>
              <CardDescription aria-live="polite">
                {inFlight
                  ? 'Uploading and reading your files…'
                  : `${processed} processed · ${failed} failed${duplicates ? ` · ${duplicates} duplicate` : ''}`}
              </CardDescription>
            </div>
          </CardHeader>
          <CardContent className="space-y-4">
            {!inFlight && failed > 0 && (
              <div
                role="status"
                className={cn('flex gap-3 rounded-lg border p-3.5 text-[13px]', TONE_CLASSES.amber)}
              >
                <AlertTriangle className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
                <div className="space-y-0.5">
                  <p className="font-semibold">
                    {failed} {failed === 1 ? 'document' : 'documents'} could not be used
                  </p>
                  <p>
                    You can continue, but the analysis cannot read{' '}
                    {failed === 1 ? 'that file' : 'those files'}. Where evidence is missing, results
                    that would be &quot;Not found&quot; or &quot;Insufficient&quot; become
                    &quot;Needs review&quot; because the answer might be in the unreadable file. The
                    report names every unreadable file.
                  </p>
                </div>
              </div>
            )}
            {!inFlight && processed === 0 && items.length > 0 && (
              <div
                role="status"
                className={cn('flex gap-3 rounded-lg border p-3.5 text-[13px]', TONE_CLASSES.slate)}
              >
                <Info className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
                <p>
                  No readable document yet. Add at least one to give the analysis evidence to cite.
                </p>
              </div>
            )}

            <div className="overflow-x-auto rounded-lg border">
              <Table aria-label="Upload results">
                <TableHeader>
                  <TableRow>
                    <TableHead scope="col">File</TableHead>
                    <TableHead scope="col">Outcome</TableHead>
                    <TableHead scope="col">Details</TableHead>
                    <TableHead scope="col" className="w-24 text-right">
                      <span className="sr-only">Actions</span>
                    </TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {items.map((item) => (
                    <ResultRow
                      key={item.id}
                      item={item}
                      doc={documents?.find((d) => d.id === item.outcome?.document_id)}
                      onRetry={onRetry}
                      onRemove={onRemove}
                    />
                  ))}
                </TableBody>
              </Table>
            </div>
          </CardContent>
        </Card>
      )}
    </div>
  )
}

function ResultRow({
  item,
  doc,
  onRetry,
  onRemove,
}: {
  item: UploadItem
  doc: DocumentOut | undefined
  onRetry: (id: string) => void
  onRemove: (id: string) => void
}) {
  const { file, outcome } = item
  return (
    <TableRow>
      <TableCell className="align-top">
        <div className="flex items-start gap-2.5">
          <FileType2 className="text-muted-foreground mt-0.5 size-4 shrink-0" aria-hidden="true" />
          <div className="min-w-0">
            <p className="font-medium break-all">{file.name}</p>
            <p className="text-muted-foreground tabular text-xs">{formatBytes(file.size)}</p>
          </div>
        </div>
      </TableCell>
      <TableCell className="align-top">
        {item.state === 'queued' && (
          <StatusBadge kind="processing" value="pending" label="Queued" />
        )}
        {item.state === 'uploading' && (
          <span
            className={cn(
              'inline-flex items-center gap-1.5 rounded-md border px-2 py-0.5 text-xs font-medium',
              TONE_CLASSES.blue,
            )}
          >
            <Loader2
              className="size-3.5 animate-spin motion-reduce:animate-none"
              aria-hidden="true"
            />
            Uploading
          </span>
        )}
        {item.state === 'error' && (
          <StatusBadge kind="upload" value="rejected" label="Not sent" tooltip={false} />
        )}
        {item.state === 'done' && outcome && (
          <StatusBadge
            kind={outcomeChip(outcome).kind}
            value={outcomeChip(outcome).value}
            label={
              outcome.outcome === 'accepted' && outcome.processing_status === 'processed'
                ? 'Processed'
                : undefined
            }
          />
        )}
      </TableCell>
      <TableCell className="align-top whitespace-normal">
        {item.state === 'queued' && (
          <span className="text-muted-foreground">Waiting to upload…</span>
        )}
        {item.state === 'uploading' && (
          <div className="space-y-1.5">
            <div
              role="progressbar"
              aria-label={`Uploading ${file.name}`}
              className="bg-muted h-1.5 w-48 max-w-full overflow-hidden rounded-full"
            >
              <div className="bg-primary h-full w-2/3 animate-pulse rounded-full" />
            </div>
            <p className="text-muted-foreground text-xs">Uploading and extracting text…</p>
          </div>
        )}
        {item.state === 'error' && (
          <p className="text-destructive text-[13px]">{item.error ?? 'The upload failed.'}</p>
        )}
        {item.state === 'done' && outcome && <OutcomeDetails outcome={outcome} doc={doc} />}
      </TableCell>
      <TableCell className="text-right align-top">
        {item.state === 'error' && (
          <Button variant="outline" size="xs" onClick={() => onRetry(item.id)}>
            <RotateCw /> Retry
          </Button>
        )}
        {item.state === 'queued' && (
          <Button variant="ghost" size="xs" onClick={() => onRemove(item.id)}>
            Remove
          </Button>
        )}
      </TableCell>
    </TableRow>
  )
}

function OutcomeDetails({
  outcome,
  doc,
}: {
  outcome: NonNullable<UploadItem['outcome']>
  doc: DocumentOut | undefined
}) {
  if (outcome.outcome === 'duplicate') {
    return (
      <p className="text-[13px]">
        An identical file is already attached to this case, so this copy was ignored.
      </p>
    )
  }
  if (isFailedOutcome(outcome)) {
    const info = outcome.error_code ? UPLOAD_ERROR_INFO[outcome.error_code] : undefined
    return (
      <div className="space-y-1 text-[13px]">
        <p className="font-semibold">{info?.title ?? 'Could not be read'}</p>
        <p>{info?.why ?? outcome.message ?? 'The file could not be processed.'}</p>
        {info && <p className="text-muted-foreground">{info.fix}</p>}
        {outcome.error_code && (
          <p className="text-muted-foreground font-mono text-xs">{outcome.error_code}</p>
        )}
      </div>
    )
  }
  const warnings = doc?.warnings ?? []
  return (
    <div className="space-y-1.5 text-[13px]">
      <p className="text-muted-foreground tabular">
        {outcome.segment_count} text segment{outcome.segment_count === 1 ? '' : 's'}
        {doc?.page_count ? ` · ${doc.page_count} page${doc.page_count === 1 ? '' : 's'}` : ''}
      </p>
      {warnings.map((w, i) => {
        const kind = String(w.kind ?? '')
        const detail = typeof w.detail === 'string' ? w.detail : ''
        return kind === 'instruction_like_text' ? (
          <p
            key={i}
            className={cn(
              'flex items-start gap-2 rounded-md border px-2.5 py-1.5 text-xs',
              TONE_CLASSES.violet,
            )}
          >
            <ShieldAlert className="mt-0.5 size-3.5 shrink-0" aria-hidden="true" />
            <span>
              <strong>Treated as data.</strong> This document contains text that looks like
              instructions to an AI system. It is never followed, and a reviewer should check it.
            </span>
          </p>
        ) : (
          <p key={i} className="text-muted-foreground flex items-start gap-2 text-xs">
            <Info className="mt-0.5 size-3.5 shrink-0" aria-hidden="true" />
            <span>{detail || kind.replace(/_/g, ' ')}</span>
          </p>
        )
      })}
    </div>
  )
}

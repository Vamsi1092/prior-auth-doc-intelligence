import { useRef, useState } from 'react'
import { FileText, Loader2, Upload, X } from 'lucide-react'
import { toast } from 'sonner'
import { isApiError, useUploadDocuments, type UploadResponse } from '@/api'
import { StatusBadge } from '@/components'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { cn } from '@/lib/utils'
import { ERROR_CODE_TEXT } from './completeness'

interface AddDocumentsDialogProps {
  open: boolean
  onOpenChange: (open: boolean) => void
  caseId: string
}

const ACCEPT = '.pdf,.txt,application/pdf,text/plain'

/** Upload PDFs / text files to the case and show a per-file outcome (accepted, duplicate, rejected). */
export function AddDocumentsDialog({ open, onOpenChange, caseId }: AddDocumentsDialogProps) {
  const upload = useUploadDocuments(caseId)
  const inputRef = useRef<HTMLInputElement>(null)
  const [files, setFiles] = useState<File[]>([])
  const [result, setResult] = useState<UploadResponse | null>(null)
  const [dragging, setDragging] = useState(false)

  const reset = () => {
    setFiles([])
    setResult(null)
  }
  const add = (list: FileList | File[] | null) => {
    if (!list) return
    setResult(null)
    setFiles((cur) => {
      const seen = new Set(cur.map((f) => `${f.name}:${f.size}`))
      return [...cur, ...Array.from(list).filter((f) => !seen.has(`${f.name}:${f.size}`))]
    })
  }

  const submit = async () => {
    try {
      const res = await upload.mutateAsync(files)
      setResult(res)
      setFiles([])
      const accepted = res.outcomes.filter((o) => o.outcome === 'accepted').length
      if (accepted > 0)
        toast.success(`${accepted} document${accepted === 1 ? '' : 's'} added`, {
          description: 'Start a new analysis to include them in the findings.',
        })
    } catch (err) {
      toast.error('Upload failed', {
        description: isApiError(err) ? `${err.message} (${err.code})` : 'Unexpected error',
      })
    }
  }

  return (
    <Dialog
      open={open}
      onOpenChange={(o) => {
        if (!o) reset()
        onOpenChange(o)
      }}
    >
      <DialogContent className="sm:max-w-xl">
        <DialogHeader>
          <DialogTitle>Add documents</DialogTitle>
          <DialogDescription>
            PDF or plain-text files. Earlier runs never change: new documents are used by the next
            analysis run.
          </DialogDescription>
        </DialogHeader>

        {!result && (
          <>
            <div
              onDragOver={(e) => {
                e.preventDefault()
                setDragging(true)
              }}
              onDragLeave={() => setDragging(false)}
              onDrop={(e) => {
                e.preventDefault()
                setDragging(false)
                add(e.dataTransfer.files)
              }}
              className={cn(
                'flex flex-col items-center gap-2 rounded-lg border-2 border-dashed px-4 py-8 text-center transition-colors',
                dragging ? 'border-primary bg-accent' : 'border-border',
              )}
            >
              <Upload className="text-muted-foreground size-5" aria-hidden="true" />
              <p className="text-[13px]">
                Drag files here or{' '}
                <Button
                  variant="link"
                  className="h-auto p-0 text-[13px]"
                  onClick={() => inputRef.current?.click()}
                >
                  browse
                </Button>
              </p>
              <p className="text-muted-foreground text-xs">
                .pdf and .txt only. Synthetic data only.
              </p>
              <input
                ref={inputRef}
                type="file"
                multiple
                accept={ACCEPT}
                aria-label="Choose files to upload"
                className="sr-only"
                onChange={(e) => {
                  add(e.target.files)
                  e.target.value = ''
                }}
              />
            </div>
            {files.length > 0 && (
              <ul aria-label="Files to upload" className="divide-y rounded-md border text-[13px]">
                {files.map((f) => (
                  <li key={`${f.name}:${f.size}`} className="flex items-center gap-2 px-3 py-1.5">
                    <FileText
                      className="text-muted-foreground size-3.5 shrink-0"
                      aria-hidden="true"
                    />
                    <span className="min-w-0 flex-1 truncate font-mono text-xs">{f.name}</span>
                    <span className="text-muted-foreground tabular text-xs">
                      {(f.size / 1024).toFixed(1)} KB
                    </span>
                    <button
                      type="button"
                      aria-label={`Remove ${f.name}`}
                      className="text-muted-foreground hover:text-foreground rounded p-0.5"
                      onClick={() => setFiles((cur) => cur.filter((x) => x !== f))}
                    >
                      <X className="size-3.5" />
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </>
        )}

        {result && (
          <ul aria-label="Upload results" className="divide-y rounded-md border text-[13px]">
            {result.outcomes.map((o, i) => (
              <li key={`${o.filename}-${i}`} className="flex items-start gap-3 px-3 py-2">
                <span className="min-w-0 flex-1">
                  <span className="block truncate font-mono text-xs font-medium">{o.filename}</span>
                  <span className="text-muted-foreground block text-xs">
                    {o.outcome === 'accepted' &&
                      `${o.segment_count} text segment${o.segment_count === 1 ? '' : 's'} extracted`}
                    {o.outcome === 'duplicate' && 'Identical to a document already in this case'}
                    {o.outcome === 'rejected' &&
                      [o.error_code && (ERROR_CODE_TEXT[o.error_code] ?? o.error_code), o.message]
                        .filter(Boolean)
                        .join(': ')}
                    {o.outcome === 'accepted' && o.processing_status === 'failed' && (
                      <span className="text-tone-red-fg"> · {o.error_code ?? 'unreadable'}</span>
                    )}
                  </span>
                </span>
                <StatusBadge kind="upload" value={o.outcome} />
              </li>
            ))}
          </ul>
        )}

        <DialogFooter>
          {result ? (
            <>
              <Button variant="outline" onClick={reset}>
                Add more
              </Button>
              <Button onClick={() => onOpenChange(false)}>Done</Button>
            </>
          ) : (
            <>
              <Button variant="outline" onClick={() => onOpenChange(false)}>
                Cancel
              </Button>
              <Button onClick={submit} disabled={files.length === 0 || upload.isPending}>
                {upload.isPending && <Loader2 className="animate-spin" />}
                Upload{' '}
                {files.length > 0 ? `${files.length} file${files.length === 1 ? '' : 's'}` : ''}
              </Button>
            </>
          )}
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

import { useMemo } from 'react'
import { ArrowLeft, FileJson, FileText, Printer } from 'lucide-react'
import { Link, useParams, useSearchParams } from 'react-router'
import {
  reportDownloadUrl,
  useReportDigest,
  useReportHtml,
  useReportJson,
  useReportSnapshots,
  useRun,
} from '@/api'
import { CopyableId, EmptyState, ErrorState, PageHeader, PageSkeleton } from '@/components'
import {
  DraftBanner,
  ReportFrame,
  ReportMeta,
  buildOptions,
  findSnapshot,
  optionParams,
  printReportHtml,
} from '@/components/report'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { Skeleton } from '@/components/ui/skeleton'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'

type Format = 'preview' | 'json'

/**
 * `/runs/:runId/report`: choose a stored snapshot (or the live draft), read the HTML report in a
 * sandboxed frame or as JSON, verify its hashes and download or print it (FR-26..FR-28).
 * Selection lives in the URL: `?view=reviewed-3&format=json`.
 */
export function ReportPage() {
  const { runId } = useParams()
  const [params, setParams] = useSearchParams()
  const run = useRun(runId)
  const snaps = useReportSnapshots(runId)

  const options = useMemo(() => buildOptions(snaps.data ?? []), [snaps.data])
  const selected = options.find((o) => o.id === params.get('view')) ?? options[0]
  const format: Format = params.get('format') === 'json' ? 'json' : 'preview'
  const p = selected ? optionParams(selected) : {}
  const ready = !!selected

  const html = useReportHtml(ready ? runId : undefined, p)
  const json = useReportJson(ready ? runId : undefined, p)
  const htmlDigest = useReportDigest(ready ? runId : undefined, 'html', p)
  const jsonDigest = useReportDigest(ready ? runId : undefined, 'json', p)

  const set = (key: string, value: string) => {
    const next = new URLSearchParams(params)
    next.set(key, value)
    setParams(next, { replace: true })
  }

  if (snaps.isLoading || run.isLoading) return <PageSkeleton />
  if (snaps.error || run.error) {
    const err = snaps.error ?? run.error
    return (
      <>
        <PageHeader title="Report" />
        <Card>
          <ErrorState
            error={err}
            title="Could not load the report"
            onRetry={() => {
              void snaps.refetch()
              void run.refetch()
            }}
          />
        </Card>
      </>
    )
  }

  const caseId = run.data?.case_id
  const ref = (json.data?.report.case as { synthetic_patient_ref?: string } | undefined)
    ?.synthetic_patient_ref
  const awaiting = run.data?.status === 'awaiting_review' || run.data?.status === 'finalizing'
  const htmlSnap = findSnapshot(snaps.data ?? [], selected, 'html')
  const jsonSnap = findSnapshot(snaps.data ?? [], selected, 'json')

  const download = (fmt: 'html' | 'json') => (
    <Button asChild variant="outline" key={fmt} disabled={!ready}>
      <a href={runId ? reportDownloadUrl(runId, fmt, p) : '#'} download={`report-${runId}.${fmt}`}>
        {fmt === 'json' ? <FileJson /> : <FileText />} Download {fmt.toUpperCase()}
      </a>
    </Button>
  )

  return (
    <>
      <PageHeader
        eyebrow={
          caseId && (
            <Link
              to={`/cases/${caseId}/runs`}
              className="text-muted-foreground hover:text-foreground inline-flex items-center gap-1 text-xs"
            >
              <ArrowLeft className="size-3.5" aria-hidden="true" /> Back to run history
            </Link>
          )
        }
        title={
          <span className="inline-flex flex-wrap items-baseline gap-x-2">
            Report
            {ref && (
              <span className="text-muted-foreground font-mono text-base font-medium">{ref}</span>
            )}
          </span>
        }
        description={
          <span className="inline-flex flex-wrap items-center gap-x-2">
            Documentation completeness check, not an authorization decision. Run{' '}
            <CopyableId value={runId} chars={8} label="run ID" />
          </span>
        }
        actions={
          <>
            {download('json')}
            {download('html')}
            <Button
              disabled={!html.data}
              onClick={() => html.data && printReportHtml(html.data.html)}
            >
              <Printer /> Print
            </Button>
          </>
        }
      />

      {!selected ? (
        <Card>
          <EmptyState
            icon={FileText}
            title="No report available"
            description="Reports appear after the run completes its analysis."
          />
        </Card>
      ) : (
        <div className="grid gap-4 xl:grid-cols-[minmax(0,1fr)_340px]">
          <div className="min-w-0 space-y-4">
            <DraftBanner
              view={selected.view}
              caseId={caseId}
              runId={runId!}
              awaitingFinalization={awaiting}
            />
            <Card className="overflow-hidden">
              <Tabs value={format} onValueChange={(v) => set('format', v)}>
                <div className="flex flex-wrap items-center justify-between gap-3 border-b px-4 pt-2">
                  <TabsList className="w-auto border-b-0">
                    <TabsTrigger value="preview">
                      <FileText className="size-3.5" aria-hidden="true" /> Report
                    </TabsTrigger>
                    <TabsTrigger value="json">
                      <FileJson className="size-3.5" aria-hidden="true" /> JSON
                    </TabsTrigger>
                  </TabsList>
                  <div className="flex items-center gap-2 pb-2">
                    <span id="snapshot-label" className="text-muted-foreground text-xs">
                      Snapshot
                    </span>
                    <Select value={selected.id} onValueChange={(v) => set('view', v)}>
                      <SelectTrigger
                        className="h-8 min-w-60 text-[13px]"
                        aria-labelledby="snapshot-label"
                      >
                        <SelectValue />
                      </SelectTrigger>
                      <SelectContent>
                        {options.map((o) => (
                          <SelectItem key={o.id} value={o.id}>
                            {o.label}
                          </SelectItem>
                        ))}
                      </SelectContent>
                    </Select>
                  </div>
                </div>
                <p className="text-muted-foreground border-b px-4 py-2 text-xs">
                  {selected.description}
                </p>
                <TabsContent value="preview" className="mt-0">
                  {html.isLoading ? (
                    <Skeleton className="m-4 h-[60vh]" />
                  ) : html.error || !html.data ? (
                    <ErrorState
                      error={html.error}
                      title="Could not load the HTML report"
                      onRetry={() => void html.refetch()}
                    />
                  ) : (
                    <ReportFrame
                      html={html.data.html}
                      title={`Report ${ref ?? runId} (${selected.label})`}
                      className="h-[78vh] min-h-[640px]"
                    />
                  )}
                </TabsContent>
                <TabsContent value="json" className="mt-0">
                  {json.isLoading ? (
                    <Skeleton className="m-4 h-[60vh]" />
                  ) : json.error || !json.data ? (
                    <ErrorState
                      error={json.error}
                      title="Could not load the JSON report"
                      onRetry={() => void json.refetch()}
                    />
                  ) : (
                    <pre
                      tabIndex={0}
                      aria-label="Report JSON"
                      className="bg-muted/30 h-[78vh] min-h-[640px] overflow-auto p-4 font-mono text-xs leading-relaxed"
                    >
                      {JSON.stringify(json.data.report, null, 2)}
                    </pre>
                  )}
                </TabsContent>
              </Tabs>
            </Card>
          </div>
          <aside aria-label="Report details" className="min-w-0 xl:sticky xl:top-20 xl:self-start">
            <ReportMeta
              option={selected}
              report={json.data?.report}
              loading={json.isLoading}
              htmlSnapshot={htmlSnap}
              jsonSnapshot={jsonSnap}
              htmlDigest={htmlDigest.data}
              jsonDigest={jsonDigest.data}
            />
          </aside>
        </div>
      )}
    </>
  )
}

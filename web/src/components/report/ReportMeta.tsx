import { CheckCircle2, CircleSlash, Loader2, ShieldAlert } from 'lucide-react'
import type { ReportSnapshot } from '@/api'
import { CopyableId } from '@/components/CopyableId'
import { StatusBadge } from '@/components/StatusBadge'
import { Timestamp } from '@/components/Timestamp'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Skeleton } from '@/components/ui/skeleton'
import { cn } from '@/lib/utils'
import type { ReportOption } from './reportUtils'

function Row({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="flex items-center justify-between gap-3 py-2 text-[13px]">
      <dt className="text-muted-foreground shrink-0">{label}</dt>
      <dd className="min-w-0 text-right font-medium">{children}</dd>
    </div>
  )
}

export interface Digest {
  served: string | null
  recomputed: string | null
}

type VerifyState = 'checking' | 'match' | 'mismatch' | 'unstored' | 'unavailable'

function verifyState(snapshot: ReportSnapshot | undefined, d: Digest | undefined): VerifyState {
  if (!d) return 'checking'
  if (!d.recomputed) return 'unavailable'
  if (!snapshot) return d.served && d.served !== d.recomputed ? 'mismatch' : 'unstored'
  return snapshot.content_hash === d.recomputed && snapshot.content_hash === d.served
    ? 'match'
    : 'mismatch'
}

const VERIFY = {
  checking: { Icon: Loader2, text: 'Verifying…', cls: 'text-muted-foreground', spin: true },
  match: {
    Icon: CheckCircle2,
    text: 'Verified: stored, served and recomputed hashes match.',
    cls: 'text-tone-green-fg',
  },
  mismatch: {
    Icon: ShieldAlert,
    text: 'Mismatch: the downloaded bytes do not match the stored hash.',
    cls: 'text-tone-red-fg',
  },
  unstored: {
    Icon: CircleSlash,
    text: 'No stored snapshot for this view: the draft is rendered live, so there is no stored hash to compare.',
    cls: 'text-muted-foreground',
  },
  unavailable: {
    Icon: CircleSlash,
    text: 'Hash recomputation needs a secure context (HTTPS or localhost).',
    cls: 'text-muted-foreground',
  },
} as const

interface Props {
  option: ReportOption | undefined
  report: Record<string, unknown> | undefined
  loading: boolean
  htmlSnapshot: ReportSnapshot | undefined
  jsonSnapshot: ReportSnapshot | undefined
  /** Digest of the HTML bytes (the verified artefact). */
  htmlDigest: Digest | undefined
  jsonDigest: Digest | undefined
}

const asRecord = (v: unknown) => (v && typeof v === 'object' ? (v as Record<string, unknown>) : {})
const asStr = (v: unknown) => (typeof v === 'string' ? v : undefined)

/** Report metadata and integrity: kind, review status, cutoff, hashes, versions. */
export function ReportMeta({
  option,
  report,
  loading,
  htmlSnapshot,
  jsonSnapshot,
  htmlDigest,
  jsonDigest,
}: Props) {
  const policy = asRecord(report?.policy)
  const run = asRecord(report?.run)
  const kind = asStr(report?.report_kind) ?? option?.view
  const pipeline =
    htmlSnapshot?.pipeline_version ?? jsonSnapshot?.pipeline_version ?? asStr(run.pipeline_version)
  const policyLabel = policy.policy_number
    ? `${String(policy.policy_number)} v${String(policy.version)}`
    : undefined
  const cutoff = report?.review_cutoff_seq ?? option?.cutoff
  const states = [
    { label: 'HTML', snapshot: htmlSnapshot, digest: htmlDigest },
    { label: 'JSON', snapshot: jsonSnapshot, digest: jsonDigest },
  ].map((x) => ({ ...x, state: verifyState(x.snapshot, x.digest) }))

  return (
    <Card>
      <CardHeader>
        <CardTitle>Report details</CardTitle>
        <CardDescription>Provenance and integrity of what you are viewing.</CardDescription>
      </CardHeader>
      <CardContent>
        {loading ? (
          <div role="status" aria-label="Loading report details" className="space-y-3 pt-1">
            {Array.from({ length: 6 }).map((_, i) => (
              <Skeleton key={i} className="h-4 w-full" />
            ))}
          </div>
        ) : (
          <>
            <dl className="divide-y">
              <Row label="Report kind">
                <span className="capitalize">{kind ?? '—'}</span>
              </Row>
              <Row label="Review status">
                {asStr(report?.review_status) ? (
                  <StatusBadge kind="review" value={asStr(report?.review_status)} />
                ) : (
                  '—'
                )}
              </Row>
              <Row label="Review cutoff">
                <span className="tabular font-mono text-xs">
                  {cutoff == null ? '—' : `seq ${String(cutoff)}`}
                </span>
              </Row>
              <Row label="Policy version">
                <span className="font-mono text-xs">{policyLabel ?? '—'}</span>
              </Row>
              <Row label="Policy config hash">
                <CopyableId
                  value={asStr(policy.config_hash)}
                  chars={10}
                  label="policy config hash"
                />
              </Row>
              <Row label="Pipeline version">
                <span className="font-mono text-xs">{pipeline ? `v${pipeline}` : '—'}</span>
              </Row>
              <Row label="Stored">
                {option?.createdAt ? (
                  <Timestamp value={option.createdAt} className="tabular" />
                ) : (
                  'Not stored (live)'
                )}
              </Row>
            </dl>

            <h3 className="mt-4 mb-1 text-[13px] font-semibold">Content hashes (SHA-256)</h3>
            <dl className="divide-y">
              <Row label="HTML (stored)">
                <CopyableId value={htmlSnapshot?.content_hash} chars={12} label="HTML hash" />
              </Row>
              <Row label="JSON (stored)">
                <CopyableId value={jsonSnapshot?.content_hash} chars={12} label="JSON hash" />
              </Row>
              {asStr(report?.content_sha256) && (
                <Row label="Embedded content">
                  <CopyableId
                    value={asStr(report?.content_sha256)}
                    chars={12}
                    label="embedded hash"
                  />
                </Row>
              )}
            </dl>

            <h3 className="mt-4 mb-2 text-[13px] font-semibold">Integrity check</h3>
            <ul className="space-y-1.5" aria-live="polite">
              {states.map(({ label, state, digest }) => {
                const v = VERIFY[state]
                return (
                  <li key={label} className={cn('flex items-start gap-2 text-xs', v.cls)}>
                    <v.Icon
                      aria-hidden="true"
                      className={cn(
                        'mt-0.5 size-3.5 shrink-0',
                        'spin' in v && v.spin && 'animate-spin motion-reduce:animate-none',
                      )}
                    />
                    <span>
                      <span className="font-semibold">{label}:</span> {v.text}
                      {state !== 'checking' && digest?.recomputed && (
                        <span className="text-muted-foreground mt-0.5 block font-mono break-all">
                          recomputed {digest.recomputed.slice(0, 16)}…
                        </span>
                      )}
                    </span>
                  </li>
                )
              })}
            </ul>
          </>
        )}
      </CardContent>
    </Card>
  )
}

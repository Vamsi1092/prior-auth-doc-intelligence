import { useRef, useState } from 'react'
import { Lock, ShieldCheck, ShieldX } from 'lucide-react'
import { toast } from 'sonner'
import { isApiError, useReviewPolicyVersion, type PolicyVersionDetail } from '@/api'
import { ConfirmDialog } from '@/components/ConfirmDialog'
import { StatusBadge } from '@/components/StatusBadge'
import { Timestamp } from '@/components/Timestamp'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Checkbox } from '@/components/ui/checkbox'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { formatAbsolute } from '@/lib/time'
import { TONE_CLASSES } from '@/lib/status'
import { cn } from '@/lib/utils'

type Decision = 'confirm' | 'reject'

function Notice({
  tone,
  icon: Icon,
  title,
  children,
}: {
  tone: 'green' | 'red' | 'amber'
  icon: typeof Lock
  title: string
  children: React.ReactNode
}) {
  return (
    <div className={cn('flex gap-3 rounded-lg border p-3.5 text-[13px]', TONE_CLASSES[tone])}>
      <Icon className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
      <div className="space-y-1">
        <p className="font-semibold">{title}</p>
        <div className="leading-relaxed">{children}</div>
      </div>
    </div>
  )
}

/**
 * Human confirmation of a policy version (FR-07). Proposed: reviewer ref + Confirm / Reject, each
 * behind a ConfirmDialog. Confirmed: immutable record. Rejected: record + explanation.
 */
export function ConfirmationPanel({ policy }: { policy: PolicyVersionDetail }) {
  const review = useReviewPolicyVersion(policy.id)
  const [reviewer, setReviewer] = useState('')
  const [checked, setChecked] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [pending, setPending] = useState<Decision | null>(null)
  const reviewerRef = useRef<HTMLInputElement>(null)
  const checkRef = useRef<HTMLButtonElement>(null)
  const label = `${policy.policy_number} v${policy.version}`

  const request = (decision: Decision) => {
    if (!reviewer.trim()) {
      setError('Enter your reviewer reference so the decision is attributable.')
      reviewerRef.current?.focus()
      return
    }
    if (decision === 'confirm' && !checked) {
      setError('Tick the box to confirm you checked every requirement against the source.')
      checkRef.current?.focus()
      return
    }
    setError(null)
    setPending(decision)
  }

  const submit = async () => {
    if (!pending) return
    try {
      const result = await review.mutateAsync({
        decision: pending,
        reviewer_ref: reviewer.trim(),
      })
      toast.success(
        result.review_status === 'confirmed'
          ? `${label} confirmed. It can now be used for analysis.`
          : `${label} rejected.`,
      )
    } catch (e) {
      toast.error(isApiError(e) ? e.message : 'The decision was not recorded.')
      throw e
    }
  }

  if (policy.review_status === 'confirmed') {
    return (
      <Card>
        <CardHeader>
          <CardTitle>Human confirmation</CardTitle>
        </CardHeader>
        <CardContent className="space-y-3">
          <Notice tone="green" icon={Lock} title="Confirmed and immutable">
            This version was confirmed by a person. Its requirements can no longer change; any edit
            needs a new version. Only confirmed versions can be analysed.
          </Notice>
          <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-2 text-[13px]">
            <dt className="text-muted-foreground">Confirmed by</dt>
            <dd className="font-mono text-xs break-all">{policy.reviewer_ref ?? '—'}</dd>
            <dt className="text-muted-foreground">Confirmed</dt>
            <dd>
              <Timestamp value={policy.reviewed_at} className="tabular" />
              {policy.reviewed_at && (
                <span className="text-muted-foreground block text-xs">
                  {formatAbsolute(policy.reviewed_at)}
                </span>
              )}
            </dd>
          </dl>
        </CardContent>
      </Card>
    )
  }

  if (policy.review_status === 'rejected') {
    return (
      <Card>
        <CardHeader>
          <CardTitle>Human confirmation</CardTitle>
        </CardHeader>
        <CardContent className="space-y-3">
          <Notice tone="red" icon={ShieldX} title="Rejected">
            A person rejected this version. It cannot be used for analysis. Create a corrected
            version to continue.
          </Notice>
          <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-2 text-[13px]">
            <dt className="text-muted-foreground">Rejected by</dt>
            <dd className="font-mono text-xs break-all">{policy.reviewer_ref ?? '—'}</dd>
            <dt className="text-muted-foreground">Rejected</dt>
            <dd>
              <Timestamp value={policy.reviewed_at} className="tabular" />
              {policy.reviewed_at && (
                <span className="text-muted-foreground block text-xs">
                  {formatAbsolute(policy.reviewed_at)}
                </span>
              )}
            </dd>
          </dl>
        </CardContent>
      </Card>
    )
  }

  return (
    <Card>
      <CardHeader className="flex-row items-center justify-between">
        <CardTitle>Human confirmation</CardTitle>
        <StatusBadge kind="policy" value="proposed" />
      </CardHeader>
      <CardContent className="space-y-4">
        <Notice tone="amber" icon={ShieldCheck} title="Awaiting your decision">
          A proposed version cannot be analysed until a person confirms it. Read every requirement
          against the source first.
        </Notice>
        <form
          className="space-y-3"
          noValidate
          onSubmit={(e) => {
            e.preventDefault()
            request('confirm')
          }}
        >
          <div className="space-y-1.5">
            <Label htmlFor="policy-reviewer">Reviewer reference</Label>
            <Input
              id="policy-reviewer"
              ref={reviewerRef}
              value={reviewer}
              maxLength={200}
              placeholder="reviewer:your-name"
              autoComplete="off"
              aria-invalid={!!error && !reviewer.trim()}
              aria-describedby={error ? 'policy-review-error' : undefined}
              onChange={(e) => {
                setReviewer(e.target.value)
                setError(null)
              }}
            />
          </div>
          <div className="flex items-start gap-2.5">
            <Checkbox
              id="policy-checked"
              ref={checkRef}
              checked={checked}
              onCheckedChange={(v) => {
                setChecked(v === true)
                setError(null)
              }}
              className="mt-0.5"
            />
            <Label
              htmlFor="policy-checked"
              className="text-muted-foreground leading-snug font-normal"
            >
              I have checked every requirement against the source.
            </Label>
          </div>
          {error && (
            <p id="policy-review-error" role="alert" className="text-destructive text-[13px]">
              {error}
            </p>
          )}
          <div className="flex flex-wrap gap-2 pt-1">
            <Button type="submit">Confirm version</Button>
            <Button type="button" variant="outline" onClick={() => request('reject')}>
              Reject
            </Button>
          </div>
        </form>
      </CardContent>

      <ConfirmDialog
        open={pending !== null}
        onOpenChange={(o) => !o && setPending(null)}
        title={pending === 'confirm' ? `Confirm ${label}?` : `Reject ${label}?`}
        destructive={pending === 'reject'}
        confirmLabel={pending === 'confirm' ? 'Confirm version' : 'Reject version'}
        onConfirm={submit}
        description={
          pending === 'confirm' ? (
            <>
              Confirmed versions are <strong>immutable</strong> and are the only versions that can
              be analysed. The decision is recorded against <code>{reviewer.trim()}</code> and
              cannot be undone; a change needs a new version.
            </>
          ) : (
            <>
              A rejected version can never be analysed. The decision is recorded against{' '}
              <code>{reviewer.trim()}</code>. Rejecting cannot be undone.
            </>
          )
        }
      />
    </Card>
  )
}

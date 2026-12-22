import { useId, useRef, useState } from 'react'
import { CheckCircle2, ClipboardCheck, FilePen, Loader2, Lock } from 'lucide-react'
import { RadioGroup as R } from 'radix-ui'
import { toast } from 'sonner'
import { isApiError, useCreateReview, type FindingStatus, type ReviewActionOut } from '@/api'
import { Button } from '@/components/ui/button'
import { Label } from '@/components/ui/label'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { Textarea } from '@/components/ui/textarea'
import { newKey } from '@/lib/ids'
import { statusMeta } from '@/lib/status'
import { cn } from '@/lib/utils'
import { FINDING_STATUS_ORDER, type ChecklistItem } from './model'

type Action = 'confirm' | 'override' | 'follow_up'

const ACTIONS: { value: Action; label: string; hint: string; icon: typeof CheckCircle2 }[] = [
  {
    value: 'confirm',
    label: 'Confirm',
    hint: 'Agree with the machine finding',
    icon: CheckCircle2,
  },
  {
    value: 'override',
    label: 'Override',
    hint: 'Change the status (reason required)',
    icon: FilePen,
  },
  {
    value: 'follow_up',
    label: 'Follow-up',
    hint: 'Record an unresolved item',
    icon: ClipboardCheck,
  },
]

const MAX_REASON = 2000

interface ReviewPanelProps {
  runId: string
  item: ChecklistItem
  reviewer: string
  /** Called when submit is blocked because "Reviewing as" is empty. */
  onReviewerMissing: () => void
}

/**
 * Confirm / Override / Follow-up form for one finding. The event key is generated once per
 * user action and reused on retry (idempotent), and replaced only after success or when the
 * payload changes.
 */
export function ReviewPanel({ runId, item, reviewer, onReviewerMissing }: ReviewPanelProps) {
  const uid = useId()
  const create = useCreateReview(runId)
  const [action, setAction] = useState<Action>('confirm')
  const [newStatus, setNewStatus] = useState<FindingStatus | ''>('')
  const [reason, setReason] = useState('')
  const [errors, setErrors] = useState<{ status?: string; reason?: string }>({})
  const [serverError, setServerError] = useState<string | null>(null)
  const attempt = useRef<{ key: string; sig: string } | null>(null)

  const isOverride = action === 'override'
  const statusChoices = FINDING_STATUS_ORDER.filter((s) => s !== item.status)

  const submit = async (e: React.FormEvent) => {
    e.preventDefault()
    setServerError(null)
    const next: { status?: string; reason?: string } = {}
    if (isOverride && !newStatus) next.status = 'Choose the new status.'
    if (isOverride && !reason.trim()) next.reason = 'An override needs a reason.'
    if (reason.length > MAX_REASON) next.reason = `Keep the reason under ${MAX_REASON} characters.`
    setErrors(next)
    if (next.status || next.reason) {
      // Same pattern as the intake form: move focus to the first invalid field.
      const id = next.status ? `${uid}-status` : `${uid}-reason`
      requestAnimationFrame(() => document.getElementById(id)?.focus())
    }
    if (!reviewer.trim()) {
      onReviewerMissing()
      return
    }
    if (next.status || next.reason) return

    const body = {
      reviewer_ref: reviewer.trim(),
      action,
      new_status: isOverride ? (newStatus as FindingStatus) : null,
      reason: reason.trim() || null,
    }
    const sig = JSON.stringify(body)
    // One key per user action: reuse on retry, regenerate if the user changed what they send.
    if (!attempt.current || attempt.current.sig !== sig) {
      attempt.current = { key: newKey('review'), sig }
    }
    try {
      const saved = await create.mutateAsync({
        findingId: item.finding.id,
        body: { ...body, event_key: attempt.current.key },
      })
      attempt.current = null
      toast.success(`Saved ${saved.action.replace('_', ' ')} on ${item.key}`, {
        description: `Review action #${saved.seq} recorded. Reviews are append-only.`,
      })
      setAction('confirm')
      setNewStatus('')
      setReason('')
      setErrors({})
    } catch (err) {
      const msg = isApiError(err) ? `${err.message} (${err.code})` : 'Unexpected error. Try again.'
      setServerError(msg)
      toast.error('Review action was not saved', { description: msg })
    }
  }

  return (
    <form onSubmit={submit} noValidate aria-label={`Review ${item.key}`} className="space-y-3">
      <R.Root
        value={action}
        onValueChange={(v) => {
          setAction(v as Action)
          setErrors({})
        }}
        aria-label="Review action"
        className="grid grid-cols-1 gap-2 sm:grid-cols-3"
      >
        {ACTIONS.map(({ value, label, hint, icon: Icon }) => (
          <R.Item
            key={value}
            value={value}
            id={`${uid}-${value}`}
            className={cn(
              'hover:bg-accent/50 flex items-start gap-2 rounded-lg border px-3 py-2 text-left transition-colors',
              'data-[state=checked]:border-primary data-[state=checked]:bg-accent data-[state=checked]:ring-primary/30 data-[state=checked]:ring-1',
            )}
          >
            <Icon className="text-muted-foreground mt-0.5 size-4 shrink-0" aria-hidden="true" />
            <span>
              <span className="block text-[13px] font-medium">{label}</span>
              <span className="text-muted-foreground block text-[11px] leading-snug">{hint}</span>
            </span>
          </R.Item>
        ))}
      </R.Root>

      {isOverride && (
        <div className="space-y-1.5">
          <Label htmlFor={`${uid}-status`} className="text-xs">
            New status <span className="text-destructive">*</span>
          </Label>
          <Select value={newStatus} onValueChange={(v) => setNewStatus(v as FindingStatus)}>
            <SelectTrigger
              id={`${uid}-status`}
              className="h-8 w-full text-[13px] sm:w-64"
              aria-invalid={!!errors.status}
              aria-describedby={errors.status ? `${uid}-status-err` : undefined}
            >
              <SelectValue placeholder="Select a status…" />
            </SelectTrigger>
            <SelectContent>
              {statusChoices.map((s) => (
                <SelectItem key={s} value={s}>
                  {statusMeta('finding', s).label}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
          {errors.status && (
            <p id={`${uid}-status-err`} role="alert" className="text-destructive text-xs">
              {errors.status}
            </p>
          )}
        </div>
      )}

      <div className="space-y-1.5">
        <div className="flex items-baseline justify-between">
          <Label htmlFor={`${uid}-reason`} className="text-xs">
            {action === 'follow_up' ? 'Follow-up note' : 'Reason'}{' '}
            {isOverride ? (
              <span className="text-destructive">*</span>
            ) : (
              <span className="text-muted-foreground font-normal">(optional)</span>
            )}
          </Label>
          <span className="text-muted-foreground tabular text-[11px]">
            {reason.length}/{MAX_REASON}
          </span>
        </div>
        <Textarea
          id={`${uid}-reason`}
          value={reason}
          onChange={(e) => setReason(e.target.value)}
          rows={3}
          className="min-h-[4.5rem] text-[13px]"
          placeholder={
            isOverride
              ? 'Why does the machine status not hold? Cite the document.'
              : action === 'follow_up'
                ? 'What is still unresolved, and who should chase it?'
                : 'Add context for the audit trail.'
          }
          aria-invalid={!!errors.reason}
          aria-describedby={errors.reason ? `${uid}-reason-err` : undefined}
        />
        {errors.reason && (
          <p id={`${uid}-reason-err`} role="alert" className="text-destructive text-xs">
            {errors.reason}
          </p>
        )}
      </div>

      {serverError && (
        <p role="alert" className="text-destructive text-xs">
          {serverError} Your action is safe to retry: it will not be recorded twice.
        </p>
      )}

      <div className="flex items-center justify-between gap-3">
        <p className="text-muted-foreground flex items-center gap-1.5 text-[11px]">
          <Lock className="size-3" aria-hidden="true" />
          Append-only: saved actions cannot be edited or deleted.
        </p>
        <Button type="submit" size="sm" disabled={create.isPending}>
          {create.isPending && <Loader2 className="animate-spin" />}
          Save review
        </Button>
      </div>
    </form>
  )
}

/** Append-only history of reviewer actions on one finding. */
export function ReviewHistory({ actions }: { actions: ReviewActionOut[] }) {
  if (actions.length === 0) return null
  const sorted = [...actions].sort((a, b) => a.seq - b.seq)
  return (
    <ol aria-label="Review history" className="relative space-y-3 border-l pl-4">
      {sorted.map((a) => (
        <li key={a.id} className="relative text-[13px]">
          <span
            aria-hidden="true"
            className="bg-primary ring-card absolute top-1.5 -left-[1.3rem] size-2 rounded-full ring-4"
          />
          <p className="flex flex-wrap items-center gap-x-2 gap-y-0.5">
            <span className="text-muted-foreground tabular font-mono text-xs">#{a.seq}</span>
            <span className="font-medium capitalize">{a.action.replace('_', '-')}</span>
            {a.new_status && (
              <span className="text-muted-foreground">
                to{' '}
                <span className="text-foreground font-medium">
                  {statusMeta('finding', a.new_status).label}
                </span>
              </span>
            )}
            <span className="text-muted-foreground font-mono text-xs">{a.reviewer_ref}</span>
            <time dateTime={a.created_at} className="text-muted-foreground tabular text-xs">
              {new Date(a.created_at).toLocaleString('en', {
                month: 'short',
                day: '2-digit',
                hour: 'numeric',
                minute: '2-digit',
              })}
            </time>
          </p>
          {a.reason && (
            <p className="text-muted-foreground mt-0.5 break-words whitespace-pre-wrap">
              {a.reason}
            </p>
          )}
        </li>
      ))}
    </ol>
  )
}

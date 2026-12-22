import { useRef, useState } from 'react'
import { Check, Copy, Flag, HelpCircle, Lock, MessageSquareQuote } from 'lucide-react'
import type { EvidenceOut, ReviewActionOut, RunDetail } from '@/api'
import { EmptyState, StatusBadge } from '@/components'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { statusMeta } from '@/lib/status'
import { CalculationView } from './CalculationView'
import { EvidenceCard } from './EvidenceCard'
import { ReviewHistory, ReviewPanel } from './ReviewPanel'
import { factById, groupEvidence, type ChecklistItem } from './model'

interface FindingDetailProps {
  item: ChecklistItem | undefined
  run: RunDetail
  actions: ReviewActionOut[]
  canReview: boolean
  reviewer: string
  onReviewerMissing: () => void
  onViewEvidence: (item: ChecklistItem, e: EvidenceOut) => void
  onSelectKey: (key: string) => void
  className?: string
  ref?: React.Ref<HTMLDivElement>
}

function Section({
  id,
  title,
  aside,
  children,
}: {
  id: string
  title: string
  aside?: React.ReactNode
  children: React.ReactNode
}) {
  return (
    <section aria-labelledby={id} className="space-y-3 border-t px-5 py-4 first:border-t-0">
      <div className="flex items-center justify-between gap-3">
        <h3 id={id} className="text-[13px] font-semibold">
          {title}
        </h3>
        {aside}
      </div>
      {children}
    </section>
  )
}

function CopyQuestion({ text }: { text: string }) {
  const [copied, setCopied] = useState(false)
  return (
    <Button
      variant="outline"
      size="xs"
      onClick={async () => {
        try {
          await navigator.clipboard.writeText(text)
          setCopied(true)
          setTimeout(() => setCopied(false), 1500)
        } catch {
          /* clipboard unavailable */
        }
      }}
    >
      {copied ? <Check className="text-tone-green-fg" /> : <Copy />}
      {copied ? 'Copied' : 'Copy question'}
      <span role="status" aria-live="polite" className="sr-only">
        {copied ? 'Documentation question copied' : ''}
      </span>
    </Button>
  )
}

/** The right-hand pane: finding status, explanation, question, evidence, calculation, review. */
export function FindingDetail({
  item,
  run,
  actions,
  canReview,
  reviewer,
  onReviewerMissing,
  onViewEvidence,
  onSelectKey,
  className,
  ref,
}: FindingDetailProps) {
  const reviewRef = useRef<HTMLDivElement>(null)

  if (!item) {
    return (
      <Card ref={ref} className={className}>
        <EmptyState
          icon={MessageSquareQuote}
          title="Select a requirement"
          description="Choose a requirement from the checklist to see its explanation, evidence and review history."
        />
      </Card>
    )
  }

  const f = item.finding
  const changed = item.status !== item.originalStatus
  const groups = groupEvidence(f.evidence)
  const mine = actions.filter((a) => a.finding_id === f.id)
  const marker = item.marker !== 'not_reviewed' ? item.marker : null

  return (
    <Card
      ref={ref}
      tabIndex={-1}
      aria-label={`Finding ${item.key}`}
      className={`${className ?? ''} overflow-hidden outline-none`}
    >
      {/* Header */}
      <div className="space-y-2 px-5 pt-4 pb-4">
        <div className="flex flex-wrap items-center gap-2">
          <span className="bg-muted rounded px-1.5 py-0.5 font-mono text-xs font-semibold">
            {item.key}
          </span>
          <span className="text-muted-foreground text-xs">
            {item.isLeaf ? 'Requirement' : 'Group result'}
          </span>
          {item.openItem && (
            <span className="bg-tone-amber-bg text-tone-amber-fg border-tone-amber-bd inline-flex items-center gap-1 rounded-md border px-1.5 py-0.5 text-xs font-medium">
              <Flag className="size-3" aria-hidden="true" /> Open item
            </span>
          )}
        </div>
        <h2 className="text-base leading-snug font-semibold">{item.title}</h2>
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5">
          <StatusBadge kind="finding" value={item.status} className="px-2.5 py-1 text-[13px]" />
          {marker && <StatusBadge kind="marker" value={marker} />}
          {changed && (
            <span className="text-muted-foreground text-xs">
              Machine finding:{' '}
              <span className="text-foreground font-medium">
                {statusMeta('finding', item.originalStatus).label}
              </span>
              {' · '}
              reviewed status{' '}
              <span className="text-foreground font-medium">
                {statusMeta('finding', item.status).label}
              </span>
            </span>
          )}
          {canReview && item.isLeaf && (
            <Button
              variant="link"
              size="xs"
              className="ml-auto h-auto p-0"
              onClick={() => {
                reviewRef.current?.scrollIntoView({ block: 'center', behavior: 'smooth' })
                reviewRef.current?.querySelector<HTMLElement>('[role="radio"]')?.focus()
              }}
            >
              Jump to review
            </Button>
          )}
        </div>
      </div>

      <Section id={`${item.key}-explanation`} title="Explanation">
        <p className="text-[13px] leading-relaxed break-words">{f.explanation}</p>
      </Section>

      {f.clarification_question && (
        <Section
          id={`${item.key}-question`}
          title="Documentation question"
          aside={<CopyQuestion text={f.clarification_question} />}
        >
          <div className="bg-accent/50 flex items-start gap-2.5 rounded-lg border px-3 py-2.5">
            <HelpCircle className="text-primary mt-0.5 size-4 shrink-0" aria-hidden="true" />
            <p className="text-[13px] leading-relaxed">{f.clarification_question}</p>
          </div>
          <p className="text-muted-foreground text-[11px]">
            Ask the provider this question to resolve the gap. Answering it needs new documentation,
            which means a new analysis run.
          </p>
        </Section>
      )}

      {item.isLeaf && (
        <Section id={`${item.key}-evidence`} title={`Evidence (${f.evidence.length})`}>
          {groups.length === 0 ? (
            <p className="text-muted-foreground text-[13px]">
              No evidence was cited for this requirement
              {item.originalStatus === 'not_found' || item.status === 'needs_review'
                ? '. Absence of evidence is not proof the care did not happen.'
                : '.'}
            </p>
          ) : (
            <div className="space-y-4">
              {groups.map((g) => (
                <div key={g.relationship} className="space-y-2">
                  <h4
                    className="text-muted-foreground flex items-baseline gap-2 text-[11px] font-semibold tracking-wide uppercase"
                    title={g.hint}
                  >
                    {g.label}
                    <span className="tabular font-normal">{g.items.length}</span>
                  </h4>
                  {g.items.map((e) => (
                    <EvidenceCard
                      key={`${e.fact_id}-${e.segment_id}-${e.char_start}`}
                      evidence={e}
                      fact={factById(run.facts, e.fact_id)}
                      onView={(ev) => onViewEvidence(item, ev)}
                    />
                  ))}
                </div>
              ))}
            </div>
          )}
        </Section>
      )}

      <Section id={`${item.key}-calc`} title="How this was determined">
        <CalculationView details={f.calculation_details} onSelectKey={onSelectKey} />
      </Section>

      {item.isLeaf && (
        <Section
          id={`${item.key}-review`}
          title="Review"
          aside={
            !canReview ? (
              <span className="text-muted-foreground flex items-center gap-1 text-[11px]">
                <Lock className="size-3" aria-hidden="true" />
                {run.status === 'awaiting_review'
                  ? ''
                  : `Run ${statusMeta('run', run.status).label.toLowerCase()}`}
              </span>
            ) : undefined
          }
        >
          <div ref={reviewRef} className="space-y-4">
            {canReview ? (
              <ReviewPanel
                key={f.id}
                runId={run.id}
                item={item}
                reviewer={reviewer}
                onReviewerMissing={onReviewerMissing}
              />
            ) : (
              <p className="text-muted-foreground text-[13px]">
                {run.status === 'completed'
                  ? 'Review is closed: this run is completed. The history below is the audit trail.'
                  : run.status === 'cancelled'
                    ? 'Review is closed: this run was cancelled.'
                    : 'Review opens when the analysis finishes and the run is awaiting review.'}
              </p>
            )}
            {mine.length > 0 ? (
              <div className="space-y-2">
                <h4 className="text-muted-foreground text-[11px] font-semibold tracking-wide uppercase">
                  Review history
                </h4>
                <ReviewHistory actions={mine} />
              </div>
            ) : (
              <p className="text-muted-foreground text-xs">
                No reviewer actions on this finding yet.
              </p>
            )}
          </div>
        </Section>
      )}
    </Card>
  )
}

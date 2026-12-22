import { FilePlus2, FileText, History, Loader2, Play, ScrollText } from 'lucide-react'
import { Link } from 'react-router'
import type { CaseDetail } from '@/api'
import { CopyableId, StatusBadge } from '@/components'
import { Button } from '@/components/ui/button'
import { lateralityLabel, pathwayLabel, procedureLabel } from '@/lib/labels'
import { formatDate } from '@/lib/time'
import { GuardedButton } from './GuardedButton'

interface WorkspaceHeaderProps {
  caseData: CaseDetail
  /** Run whose report is available (completed), if any. */
  reportRunId?: string
  startBlockedReason: string | null
  starting: boolean
  onStart: () => void
  onAddDocuments: () => void
}

/** Case identity, context chips and the case-level actions. Renders the page <h1>. */
export function WorkspaceHeader({
  caseData,
  reportRunId,
  startBlockedReason,
  starting,
  onStart,
  onAddDocuments,
}: WorkspaceHeaderProps) {
  const policy = caseData.policy_version
  return (
    <header className="mb-4 space-y-2">
      <div className="flex flex-wrap items-center justify-between gap-x-6 gap-y-2">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
          <h1 className="font-mono text-xl font-semibold tracking-tight">
            {caseData.synthetic_patient_ref}
          </h1>
          <CopyableId value={caseData.id} label="case ID" chars={8} />
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Button variant="outline" size="sm" asChild>
            <Link to={`/cases/${caseData.id}/runs`}>
              <History /> Run history
            </Link>
          </Button>
          {reportRunId && (
            <Button variant="outline" size="sm" asChild>
              <Link to={`/runs/${reportRunId}/report`}>
                <FileText /> Report
              </Link>
            </Button>
          )}
          <Button variant="outline" size="sm" onClick={onAddDocuments}>
            <FilePlus2 /> Add documents
          </Button>
          <GuardedButton
            size="sm"
            blockedReason={startBlockedReason}
            onClick={onStart}
            disabled={starting}
          >
            {starting ? <Loader2 className="animate-spin" /> : <Play />}
            Start analysis
          </GuardedButton>
        </div>
      </div>
      <div className="flex flex-wrap items-center gap-x-2.5 gap-y-1.5 text-[13px]">
        <span className="text-foreground font-medium">
          {procedureLabel(caseData.procedure)} · {lateralityLabel(caseData.laterality)}
        </span>
        <span className="text-muted-foreground">Requested {formatDate(caseData.request_date)}</span>
        <span aria-hidden="true" className="bg-border h-3.5 w-px" />
        <span>{pathwayLabel(caseData.selected_pathway)}</span>
        <StatusBadge kind="scope" value={caseData.scope_status} />
        <span aria-hidden="true" className="bg-border h-3.5 w-px" />
        <Link
          to={`/policies/${caseData.policy_version_id}`}
          className="text-primary inline-flex items-center gap-1 font-mono text-xs font-medium hover:underline"
          aria-label={`Policy ${policy.policy_number} version ${policy.version}`}
        >
          <ScrollText className="size-3.5" aria-hidden="true" />
          {policy.policy_number} v{policy.version}
        </Link>
        <StatusBadge kind="policy" value={policy.review_status} compact />
      </div>
    </header>
  )
}

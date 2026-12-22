/**
 * The ONE place status vocabulary lives: label, icon and colour tone per status value.
 * Every chip pairs an icon with text (never colour alone). Use <StatusBadge kind value />
 * rather than reading this map directly.
 */
import {
  AlertTriangle,
  Ban,
  CheckCircle2,
  CircleDashed,
  CircleDot,
  ClipboardCheck,
  Clock,
  FilePen,
  FileX2,
  GitCompareArrows,
  HelpCircle,
  Hourglass,
  Loader2,
  MinusCircle,
  RefreshCw,
  SearchX,
  ShieldAlert,
  ShieldCheck,
  XCircle,
  type LucideIcon,
} from 'lucide-react'

export type Tone = 'green' | 'amber' | 'red' | 'orange' | 'violet' | 'blue' | 'slate'

export interface StatusMeta {
  label: string
  icon: LucideIcon
  tone: Tone
  /** Short plain-language meaning, used as a tooltip / title. */
  description: string
  /** Icon should spin (in-flight states). */
  spin?: boolean
}

export const STATUS_KINDS = [
  'finding',
  'run',
  'review',
  'processing',
  'policy',
  'scope',
  'marker',
  'upload',
] as const
export type StatusKind = (typeof STATUS_KINDS)[number]

export const STATUS_META = {
  /** Finding / requirement status (PRD "Evidence status semantics"). */
  finding: {
    supported: {
      label: 'Supported',
      icon: CheckCircle2,
      tone: 'green',
      description: 'Evidence in the documents satisfies the requirement.',
    },
    insufficient: {
      label: 'Insufficient',
      icon: AlertTriangle,
      tone: 'amber',
      description: 'Some evidence exists but it does not fully meet the requirement.',
    },
    not_found: {
      label: 'Not found',
      icon: SearchX,
      tone: 'slate',
      description: 'No evidence for this requirement was found in the documents.',
    },
    conflicting: {
      label: 'Conflicting',
      icon: GitCompareArrows,
      tone: 'red',
      description: 'Documents contain evidence that contradicts each other.',
    },
    needs_review: {
      label: 'Needs review',
      icon: HelpCircle,
      tone: 'violet',
      description: 'The system cannot decide safely; a person must review.',
    },
    not_applicable: {
      label: 'Not applicable',
      icon: MinusCircle,
      tone: 'slate',
      description: 'The requirement does not apply to this case.',
    },
  },
  run: {
    queued: { label: 'Queued', icon: Clock, tone: 'slate', description: 'Waiting for the worker.' },
    running: {
      label: 'Running',
      icon: Loader2,
      tone: 'blue',
      description: 'The analysis is in progress.',
      spin: true,
    },
    awaiting_review: {
      label: 'Awaiting review',
      icon: Hourglass,
      tone: 'violet',
      description: 'Analysis finished; a reviewer must act before the report is final.',
    },
    finalizing: {
      label: 'Finalizing',
      icon: RefreshCw,
      tone: 'blue',
      description: 'Producing the final report.',
      spin: true,
    },
    completed: {
      label: 'Completed',
      icon: CheckCircle2,
      tone: 'green',
      description: 'The run finished and the report is final.',
    },
    failed: {
      label: 'Failed',
      icon: XCircle,
      tone: 'red',
      description: 'The run stopped with an error.',
    },
    cancelled: {
      label: 'Cancelled',
      icon: Ban,
      tone: 'slate',
      description: 'A reviewer cancelled the run.',
    },
  },
  review: {
    unreviewed: {
      label: 'Unreviewed',
      icon: CircleDashed,
      tone: 'slate',
      description: 'No reviewer action has been recorded.',
    },
    in_progress: {
      label: 'In progress',
      icon: CircleDot,
      tone: 'blue',
      description: 'A reviewer has started but not finished.',
    },
    reviewed_with_open_items: {
      label: 'Open items',
      icon: ClipboardCheck,
      tone: 'amber',
      description: 'Reviewed, with follow-ups or unresolved items remaining.',
    },
    reviewed: {
      label: 'Reviewed',
      icon: ShieldCheck,
      tone: 'green',
      description: 'Every finding has been reviewed with no open items.',
    },
  },
  processing: {
    pending: { label: 'Pending', icon: Clock, tone: 'slate', description: 'Not processed yet.' },
    processed: {
      label: 'Processed',
      icon: CheckCircle2,
      tone: 'green',
      description: 'Text extracted and segmented.',
    },
    failed: {
      label: 'Failed',
      icon: FileX2,
      tone: 'red',
      description: 'The document could not be read.',
    },
  },
  policy: {
    proposed: {
      label: 'Proposed',
      icon: FilePen,
      tone: 'amber',
      description: 'Not yet confirmed by a human; cannot be used for runs.',
    },
    confirmed: {
      label: 'Confirmed',
      icon: ShieldCheck,
      tone: 'green',
      description: 'A human confirmed these requirements.',
    },
    rejected: {
      label: 'Rejected',
      icon: Ban,
      tone: 'red',
      description: 'A human rejected this version.',
    },
  },
  scope: {
    supported: {
      label: 'In scope',
      icon: ShieldCheck,
      tone: 'green',
      description: 'The selected pathway is supported by the policy.',
    },
    unsupported: {
      label: 'Out of scope',
      icon: ShieldAlert,
      tone: 'orange',
      description: 'The selected pathway is not supported; analysis will not run.',
    },
  },
  /** Per-finding reviewer marker (`review_marker` in the review API). */
  marker: {
    not_reviewed: {
      label: 'Not reviewed',
      icon: CircleDashed,
      tone: 'slate',
      description: 'No reviewer action on this finding.',
    },
    confirmed: {
      label: 'Confirmed',
      icon: CheckCircle2,
      tone: 'green',
      description: 'A reviewer confirmed the machine finding.',
    },
    overridden: {
      label: 'Overridden',
      icon: FilePen,
      tone: 'violet',
      description: 'A reviewer changed the status.',
    },
    follow_up: {
      label: 'Follow-up',
      icon: ClipboardCheck,
      tone: 'amber',
      description: 'A reviewer recorded a follow-up.',
    },
  },
  upload: {
    accepted: {
      label: 'Accepted',
      icon: CheckCircle2,
      tone: 'green',
      description: 'Stored and processed.',
    },
    duplicate: {
      label: 'Duplicate',
      icon: RefreshCw,
      tone: 'slate',
      description: 'Identical file already uploaded to this case.',
    },
    rejected: {
      label: 'Rejected',
      icon: XCircle,
      tone: 'red',
      description: 'The file was refused.',
    },
  },
} as const satisfies Record<StatusKind, Record<string, StatusMeta>>

/** Metadata for any (kind, value); unknown values degrade gracefully to a neutral chip. */
export function statusMeta(kind: StatusKind, value: string | null | undefined): StatusMeta {
  const table = STATUS_META[kind] as Record<string, StatusMeta>
  const known = value ? table[value] : undefined
  if (known) return known
  return {
    label: value ? value.replace(/_/g, ' ').replace(/^./, (c) => c.toUpperCase()) : 'None',
    icon: CircleDashed,
    tone: 'slate',
    description: '',
  }
}

/** Run statuses that are still moving; queries poll while a run is in one of these. */
export const ACTIVE_RUN_STATUSES = ['queued', 'running', 'finalizing'] as const

export function isRunActive(status: string | undefined | null): boolean {
  return !!status && (ACTIVE_RUN_STATUSES as readonly string[]).includes(status)
}

/** Tailwind classes for a tone (bg + text + border). Full class names so Tailwind can see them. */
export const TONE_CLASSES: Record<Tone, string> = {
  green: 'bg-tone-green-bg text-tone-green-fg border-tone-green-bd',
  amber: 'bg-tone-amber-bg text-tone-amber-fg border-tone-amber-bd',
  red: 'bg-tone-red-bg text-tone-red-fg border-tone-red-bd',
  orange: 'bg-tone-orange-bg text-tone-orange-fg border-tone-orange-bd',
  violet: 'bg-tone-violet-bg text-tone-violet-fg border-tone-violet-bd',
  blue: 'bg-tone-blue-bg text-tone-blue-fg border-tone-blue-bd',
  slate: 'bg-tone-slate-bg text-tone-slate-fg border-tone-slate-bd',
}

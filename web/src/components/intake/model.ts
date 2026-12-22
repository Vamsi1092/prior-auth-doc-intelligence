/** Shared types and pure helpers for the New case intake wizard. */
import type { CaseCreate, CaseLaterality, Pathway, UploadOutcome } from '@/api'

export type FieldName = 'ref' | 'laterality' | 'requestDate' | 'pathway' | 'policyVersionId'
export type FieldErrors = Partial<Record<FieldName, string>>

export interface CaseFormValues {
  ref: string
  laterality: CaseLaterality | ''
  requestDate: string
  pathway: Pathway | ''
  policyVersionId: string
}

export const REF_PATTERN = /^SYN-[A-Z0-9-]{3,32}$/

/** Upper-case, trim spaces: the field auto-formats as the user types. */
export const normalizeRef = (raw: string) => raw.toUpperCase().replace(/\s+/g, '')

/** Mirrors the API pattern with a hint that says what to fix. Empty is "required", not "invalid". */
export function validateRef(ref: string): string | null {
  if (!ref) return 'Enter a synthetic patient reference, for example SYN-0101.'
  if (!ref.startsWith('SYN-')) return 'Must start with SYN- (synthetic data only).'
  const rest = ref.slice(4)
  if (rest.length < 3) return `Add at least ${3 - rest.length} more character(s) after SYN-.`
  if (rest.length > 32) return 'At most 32 characters after SYN-.'
  if (!/^[A-Z0-9-]+$/.test(rest)) return 'Use only capital letters, digits and hyphens after SYN-.'
  return null
}

export function validateDetails(values: CaseFormValues): FieldErrors {
  const errors: FieldErrors = {}
  const ref = validateRef(values.ref)
  if (ref) errors.ref = ref
  if (!values.laterality) errors.laterality = 'Choose the side stated on the order.'
  if (!values.requestDate) errors.requestDate = 'Enter the date of the request.'
  else if (
    !/^\d{4}-\d{2}-\d{2}$/.test(values.requestDate) ||
    Number.isNaN(Date.parse(values.requestDate))
  )
    errors.requestDate = 'Enter a valid date.'
  if (!values.pathway) errors.pathway = 'Choose the policy pathway the request falls under.'
  if (!values.policyVersionId) errors.policyVersionId = 'Choose a confirmed policy version.'
  return errors
}

/** Field order on screen: used to move focus to the first error. */
export const FIELD_ORDER: FieldName[] = [
  'ref',
  'laterality',
  'requestDate',
  'pathway',
  'policyVersionId',
]

export function toCasePayload(v: CaseFormValues): CaseCreate {
  return {
    synthetic_patient_ref: v.ref,
    procedure: 'knee_mri',
    laterality: v.laterality as CaseLaterality,
    request_date: v.requestDate,
    selected_pathway: v.pathway as Pathway,
    policy_version_id: v.policyVersionId,
  }
}

const LOC_TO_FIELD: Record<string, FieldName> = {
  synthetic_patient_ref: 'ref',
  laterality: 'laterality',
  request_date: 'requestDate',
  selected_pathway: 'pathway',
  policy_version_id: 'policyVersionId',
}

/** Map FastAPI 422 `detail[].loc` entries to form fields; leftovers go in `form`. */
export function mapServerErrors(details: unknown): { fields: FieldErrors; form: string[] } {
  const fields: FieldErrors = {}
  const form: string[] = []
  if (!Array.isArray(details)) return { fields, form }
  for (const item of details) {
    if (!item || typeof item !== 'object') continue
    const { loc, msg } = item as { loc?: unknown[]; msg?: unknown }
    const text = typeof msg === 'string' ? msg : 'Invalid value.'
    const field = LOC_TO_FIELD[String(loc?.[loc.length - 1] ?? '')]
    if (field) fields[field] = text
    else form.push(text)
  }
  return { fields, form }
}

/** Pathways: one-line meaning from docs/policy-scope.md. */
export const PATHWAY_CHOICES: { value: Pathway; title: string; blurb: string }[] = [
  {
    value: 'non_injury_persistent_pain',
    title: 'Non-injury persistent pain',
    blurb:
      'Ongoing knee pain without a specific injury. Checks symptoms, 28+ days of conservative treatment, response, a recent X-ray and side match.',
  },
  {
    value: 'acute_injury',
    title: 'Acute injury',
    blurb: 'A recent knee injury. Part of the policy structure, but not analysed in this version.',
  },
]

export const LATERALITY_CHOICES: { value: CaseLaterality; label: string }[] = [
  { value: 'left', label: 'Left' },
  { value: 'right', label: 'Right' },
  { value: 'bilateral', label: 'Bilateral' },
]

/** Plain-language explanation of every document error code (impact on the analysis included). */
export const UPLOAD_ERROR_INFO: Record<string, { title: string; why: string; fix: string }> = {
  FILE_ENCRYPTED: {
    title: 'Password-protected',
    why: 'The PDF is encrypted, so its text cannot be read.',
    fix: 'Remove the password and upload it again.',
  },
  FILE_CORRUPT: {
    title: 'Corrupt file',
    why: 'The file is damaged or truncated and cannot be opened.',
    fix: 'Re-export or re-scan it, then upload again.',
  },
  FILE_IMAGE_ONLY: {
    title: 'Image-only (unreadable)',
    why: 'The PDF holds only images, such as a scan. OCR is not supported, so no text could be extracted.',
    fix: 'Upload a text-based PDF or a .txt transcription.',
  },
  FILE_EMPTY: {
    title: 'No text found',
    why: 'The file contains no readable text.',
    fix: 'Check the file and upload a version with content.',
  },
  FILE_UNSUPPORTED: {
    title: 'Unsupported file',
    why: 'Only PDF and UTF-8 plain-text (.txt) files are accepted, and the content must match the extension.',
    fix: 'Convert it to PDF or .txt.',
  },
  LIMIT_EXCEEDED: {
    title: 'Too large',
    why: 'The file is over the size or page limit.',
    fix: 'Split it or reduce its size.',
  },
}

export type RowState = 'queued' | 'uploading' | 'done' | 'error'

export interface UploadItem {
  id: string
  file: File
  state: RowState
  outcome?: UploadOutcome
  /** Request-level failure (network / validation), not a per-file outcome. */
  error?: string
}

/** Chip to show for a finished item. */
export function outcomeChip(o: UploadOutcome): { kind: 'upload' | 'processing'; value: string } {
  if (o.outcome === 'duplicate') return { kind: 'upload', value: 'duplicate' }
  if (o.outcome === 'rejected') return { kind: 'upload', value: 'rejected' }
  return o.processing_status === 'failed'
    ? { kind: 'processing', value: 'failed' }
    : { kind: 'processing', value: 'processed' }
}

/** True when the file did not become usable evidence. */
export const isFailedOutcome = (o: UploadOutcome) =>
  o.outcome === 'rejected' || (o.outcome === 'accepted' && o.processing_status === 'failed')

export function formatBytes(n: number): string {
  if (n < 1024) return `${n} B`
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(n < 10 * 1024 ? 1 : 0)} KB`
  return `${(n / (1024 * 1024)).toFixed(1)} MB`
}

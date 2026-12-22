import type { RunDetail } from '@/api'

export interface UnreadableDoc {
  filename: string
  errorCode: string | null
  documentId: string | null
}
export interface DocWarning {
  kind: string
  filename: string
  documentId: string | null
}
export interface Completeness {
  unreadable: UnreadableDoc[]
  warnings: DocWarning[]
  documentsTotal: number | null
  documentsReadable: number | null
}

const str = (v: unknown): string | null => (typeof v === 'string' ? v : null)
const num = (v: unknown): number | null => (typeof v === 'number' ? v : null)
const arr = (v: unknown): Record<string, unknown>[] =>
  Array.isArray(v) ? (v.filter((x) => x && typeof x === 'object') as Record<string, unknown>[]) : []

/**
 * `RunDetail.completeness` is an untyped object in the contract; read the keys we know defensively.
 * Falls back to the manifest so a failed document is named even if `completeness` is empty.
 */
export function readCompleteness(
  run: Pick<RunDetail, 'completeness' | 'manifest'> | undefined,
): Completeness {
  const c = (run?.completeness ?? {}) as Record<string, unknown>
  const unreadable: UnreadableDoc[] = arr(c.unreadable_documents).map((d) => ({
    filename: str(d.filename) ?? 'Unnamed document',
    errorCode: str(d.error_code),
    documentId: str(d.document_id),
  }))
  if (unreadable.length === 0) {
    for (const m of run?.manifest ?? []) {
      if (m.processing_status === 'failed')
        unreadable.push({
          filename: m.filename,
          errorCode: m.error_code,
          documentId: m.document_id,
        })
    }
  }
  const warnings: DocWarning[] = arr(c.document_warnings).map((w) => ({
    kind: str(w.kind) ?? 'warning',
    filename: str(w.filename) ?? 'Unnamed document',
    documentId: str(w.document_id),
  }))
  return {
    unreadable,
    warnings,
    documentsTotal: num(c.documents_total),
    documentsReadable: num(c.documents_readable),
  }
}

export const ERROR_CODE_TEXT: Record<string, string> = {
  FILE_IMAGE_ONLY: 'scanned image, no text layer',
  FILE_ENCRYPTED: 'password protected',
  FILE_CORRUPT: 'corrupt file',
  FILE_EMPTY: 'empty file',
  FILE_UNSUPPORTED: 'unsupported file type',
  LIMIT_EXCEEDED: 'over the size or page limit',
}

export const WARNING_TEXT: Record<string, string> = {
  instruction_like_text:
    'contains instruction-like text. It was treated as document data and never followed.',
}

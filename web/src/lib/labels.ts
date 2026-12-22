/** Human labels for API enums that are not statuses (statuses live in lib/status.ts). */
export const PROCEDURE_LABEL: Record<string, string> = { knee_mri: 'Knee MRI' }
export const LATERALITY_LABEL: Record<string, string> = {
  left: 'Left',
  right: 'Right',
  bilateral: 'Bilateral',
}
export const PATHWAY_LABEL: Record<string, string> = {
  non_injury_persistent_pain: 'Non-injury persistent pain',
  acute_injury: 'Acute injury',
}

const fallback = (v: string) => v.replace(/_/g, ' ').replace(/^./, (c) => c.toUpperCase())
export const procedureLabel = (v: string) => PROCEDURE_LABEL[v] ?? fallback(v)
export const lateralityLabel = (v: string) => LATERALITY_LABEL[v] ?? fallback(v)
export const pathwayLabel = (v: string) => PATHWAY_LABEL[v] ?? fallback(v)

/** Short pathway label for dense tables; use `pathwayLabel` elsewhere. */
export const pathwayShort = (v: string) =>
  v === 'non_injury_persistent_pain'
    ? 'Persistent pain'
    : v === 'acute_injury'
      ? 'Acute injury'
      : fallback(v)

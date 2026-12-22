import { clsx, type ClassValue } from 'clsx'
import { twMerge } from 'tailwind-merge'

/** Merge Tailwind class names; later classes win. */
export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs))
}

/** `non_injury_persistent_pain` -> `Non injury persistent pain` */
export function humanize(value: string | null | undefined): string {
  if (!value) return '—'
  const s = value.replace(/_/g, ' ')
  return s.charAt(0).toUpperCase() + s.slice(1)
}

/** First 8 characters of an id/hash, for dense display next to a copy button. */
export function shortId(value: string | null | undefined, n = 8): string {
  return value ? value.slice(0, n) : '—'
}

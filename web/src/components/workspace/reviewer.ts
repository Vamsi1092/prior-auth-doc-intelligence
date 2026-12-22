import { useCallback, useState } from 'react'

const STORAGE_KEY = 'dox-reviewer'
export const DEFAULT_REVIEWER = 'reviewer:demo'

function read(): string {
  try {
    return localStorage.getItem(STORAGE_KEY) ?? DEFAULT_REVIEWER
  } catch {
    return DEFAULT_REVIEWER
  }
}

/** "Reviewing as" identity, persisted in localStorage. */
export function useReviewer(): [string, (v: string) => void] {
  const [reviewer, setReviewer] = useState(read)
  const update = useCallback((v: string) => {
    setReviewer(v)
    try {
      localStorage.setItem(STORAGE_KEY, v)
    } catch {
      /* storage unavailable: keep in memory */
    }
  }, [])
  return [reviewer, update]
}

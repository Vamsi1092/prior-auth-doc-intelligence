import { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react'
import { useResolvedPath } from 'react-router'

type Labels = Record<string, string>
interface Ctx {
  labels: Labels
  setLabel: (pathname: string, label: string | undefined) => void
}
const BreadcrumbCtx = createContext<Ctx>({ labels: {}, setLabel: () => {} })

export function BreadcrumbProvider({ children }: { children: React.ReactNode }) {
  const [labels, setLabels] = useState<Labels>({})
  const setLabel = useCallback((pathname: string, label: string | undefined) => {
    setLabels((prev) => {
      if (prev[pathname] === label) return prev
      const next = { ...prev }
      if (label === undefined) delete next[pathname]
      else next[pathname] = label
      return next
    })
  }, [])
  const value = useMemo(() => ({ labels, setLabel }), [labels, setLabel])
  return <BreadcrumbCtx.Provider value={value}>{children}</BreadcrumbCtx.Provider>
}

// eslint-disable-next-line react-refresh/only-export-components
export function useBreadcrumbLabels() {
  return useContext(BreadcrumbCtx).labels
}

/**
 * Give the CURRENT route (the one whose element calls this hook) a dynamic breadcrumb label once data has loaded, e.g.
 * `useCrumb(caseQuery.data?.synthetic_patient_ref)`. Pass undefined while loading.
 */
// eslint-disable-next-line react-refresh/only-export-components
export function useCrumb(label: string | undefined) {
  const { pathname } = useResolvedPath('.')
  const { setLabel } = useContext(BreadcrumbCtx)
  useEffect(() => {
    setLabel(pathname, label)
    return () => setLabel(pathname, undefined)
  }, [pathname, label, setLabel])
}

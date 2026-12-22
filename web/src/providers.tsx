import { useState } from 'react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { isApiError } from '@/api/errors'
import { Toaster } from '@/components/Toaster'
import { TooltipProvider } from '@/components/ui/tooltip'
import { BreadcrumbProvider } from '@/lib/breadcrumbs'
import { ThemeProvider } from '@/lib/theme'

export function createQueryClient() {
  return new QueryClient({
    defaultOptions: {
      queries: {
        staleTime: 15_000,
        refetchOnWindowFocus: true,
        // Never retry client errors (4xx) or an unreachable API more than once.
        retry: (count, error) =>
          isApiError(error)
            ? error.status >= 400 && error.status < 500
              ? false
              : count < 1
            : count < 1,
      },
      mutations: { retry: false },
    },
  })
}

/** Theme, server-state cache, tooltips, breadcrumbs and toasts. Wrap the router (and tests). */
export function Providers({
  children,
  client,
}: {
  children: React.ReactNode
  client?: QueryClient
}) {
  const [fallback] = useState(createQueryClient)
  const qc = client ?? fallback
  return (
    <ThemeProvider>
      <QueryClientProvider client={qc}>
        <TooltipProvider>
          <BreadcrumbProvider>
            {children}
            <Toaster />
          </BreadcrumbProvider>
        </TooltipProvider>
      </QueryClientProvider>
    </ThemeProvider>
  )
}

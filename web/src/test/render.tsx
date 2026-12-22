import { render } from '@testing-library/react'
import { createMemoryRouter, RouterProvider, type RouteObject } from 'react-router'
import { QueryClient } from '@tanstack/react-query'
import { Providers } from '@/providers'

/** Render routes inside all app providers with a fresh, non-retrying QueryClient. */
export function renderRoutes(routes: RouteObject[], initialEntries: string[] = ['/']) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false, staleTime: 0 }, mutations: { retry: false } },
  })
  const router = createMemoryRouter(routes, { initialEntries })
  const utils = render(
    <Providers client={client}>
      <RouterProvider router={router} />
    </Providers>,
  )
  return { ...utils, router, client }
}

/** Render a single element inside providers + a memory router. */
export function renderWithProviders(ui: React.ReactElement, path = '/') {
  return renderRoutes([{ path: '*', element: ui }], [path])
}

import { createBrowserRouter, Outlet, useParams, type RouteObject } from 'react-router'
import { useCase } from '@/api'
import { AppShell, RouteError, type RouteHandle } from '@/components'
import { useCrumb } from '@/lib/breadcrumbs'
import { CasesPage } from '@/pages/CasesPage'
import { DashboardPage } from '@/pages/DashboardPage'
import { NotFoundPage } from '@/pages/NotFoundPage'
import { NewCasePage } from '@/pages/intake'
import { PoliciesPage, PolicyDetailPage } from '@/pages/policies'
import { ReportPage } from '@/pages/report'
import { RunHistoryPage, RunsPage } from '@/pages/runs'
import { WorkspacePage } from '@/pages/workspace'

/** Wraps every /cases/:caseId/* page: sets the breadcrumb to the case's synthetic ref. */
function CaseLayout() {
  const { caseId } = useParams()
  const { data } = useCase(caseId)
  useCrumb(data?.synthetic_patient_ref)
  return <Outlet />
}

/**
 * The route table (code-based React Router data router). One place for every URL.
 * `handle.crumb` is the static breadcrumb label; call `useCrumb(label)` in a page for a
 * dynamic one. To add a page: create `src/pages/FooPage.tsx`, add a route here, add a nav
 * item in `components/AppShell.tsx` if it is top-level.
 */
export const routes: RouteObject[] = [
  {
    element: <AppShell />,
    errorElement: <RouteError />,
    children: [
      {
        index: true,
        element: <DashboardPage />,
        handle: { crumb: 'Dashboard' } satisfies RouteHandle,
      },
      {
        path: 'cases',
        handle: { crumb: 'Cases' } satisfies RouteHandle,
        children: [
          { index: true, element: <CasesPage /> },
          {
            path: 'new',
            element: <NewCasePage />,
            handle: { crumb: 'New case' } satisfies RouteHandle,
          },
          {
            path: ':caseId',
            element: <CaseLayout />,
            handle: { crumb: 'Case' } satisfies RouteHandle,
            children: [
              { index: true, element: <WorkspacePage /> },
              {
                path: 'runs',
                element: <RunHistoryPage />,
                handle: { crumb: 'Run history' } satisfies RouteHandle,
              },
            ],
          },
        ],
      },
      {
        path: 'runs',
        handle: { crumb: 'Runs' } satisfies RouteHandle,
        children: [
          { index: true, element: <RunsPage /> },
          {
            path: ':runId/report',
            element: <ReportPage />,
            handle: { crumb: 'Report' } satisfies RouteHandle,
          },
        ],
      },
      {
        path: 'policies',
        handle: { crumb: 'Policies' } satisfies RouteHandle,
        children: [
          { index: true, element: <PoliciesPage /> },
          {
            path: ':versionId',
            element: <PolicyDetailPage />,
            handle: { crumb: 'Policy version' } satisfies RouteHandle,
          },
        ],
      },
      {
        path: '*',
        element: <NotFoundPage />,
        handle: { crumb: 'Not found' } satisfies RouteHandle,
      },
    ],
  },
]

export const createRouter = () => createBrowserRouter(routes)

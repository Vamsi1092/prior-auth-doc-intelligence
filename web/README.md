# Dox web: the React frontend

Enterprise-style UI for the Prior Authorization Documentation Intelligence project. It talks to the
FastAPI backend **over HTTP only** (never imports `priorauth`, never touches the database).
Synthetic data only: every patient ref starts with `SYN-`.

Stack (pinned in `package.json`): Vite 8 · React 19 · TypeScript 5.9 (strict) · Tailwind CSS 4 ·
shadcn/ui-style components on Radix (`radix-ui`) · lucide-react icons · TanStack Query 5 (server
state) · TanStack Table 8 · React Router 8 (code-based data router) · openapi-typescript +
openapi-fetch (typed client) · sonner (toasts) · Vitest + Testing Library + MSW · ESLint + Prettier.

## Run it

```powershell
cd web
npm install
npm run dev          # http://127.0.0.1:5173  (API expected on http://127.0.0.1:8000)
npm run gen:api      # regenerate src/api/schema.d.ts from openapi.json
npm test             # vitest (jsdom, MSW)
npm run typecheck
npm run lint
npm run build        # tsc -b && vite build -> dist/
```

The browser only calls `/api/*`. Vite proxies it to the API and strips the prefix (`/api/cases` ->
`/cases`), so the backend needs no CORS. To point at another API:
`$env:VITE_API_PROXY_TARGET="http://127.0.0.1:8001"; npm run dev`.

Refresh the contract after any backend schema change (from the repo root):

```powershell
uv run python -c "from priorauth.api.main import create_app; import json; json.dump(create_app().openapi(), open('web/openapi.json','w'), indent=1)"
cd web; npm run gen:api; npm run typecheck
```

`typecheck` then tells you exactly which UI code the contract change broke.

## Folder structure

```
web/
  openapi.json            API contract snapshot (committed; generated from the running app)
  vite.config.ts          dev proxy /api -> :8000, '@' alias -> src/, vitest config
  src/
    main.tsx              entry: <Providers><RouterProvider/></Providers>
    providers.tsx         Theme + QueryClient + Tooltip + Breadcrumb + Toaster
    routes.tsx            THE route table (every URL lives here)
    index.css             design tokens (light/dark), Tailwind theme, base styles
    api/
      schema.d.ts         GENERATED. never edit
      types.ts            friendly aliases (CaseListItem, RunDetail, FindingStatus, ...)
      client.ts           typed openapi-fetch client `api`, `call()`, `rawFetch()`, `apiUrl()`
      errors.ts           ApiError + parseErrorBody (API envelope, FastAPI 422, network)
      keys.ts             query-key factory
      hooks/              one file per resource: cases, runs, reviews, reports, policies, health
    components/
      ui/                 shadcn primitives (button, card, dialog, select, table, tabs, ...)
      *.tsx               app components (catalogue below); exported from components/index.ts
    lib/                  status.ts (ALL status vocabulary), labels.ts, time.ts, theme.tsx, ...
    pages/                one file per screen: <Name>Page.tsx (+ __tests__/)
    test/                 MSW server, default handlers, fixtures, render helpers
```

Import with the `@/` alias: `import { DataTable } from '@/components'`, `import { useCases } from '@/api'`.

## Routing convention

React Router in **code-based data-router** mode: all routes are objects in `src/routes.tsx`.

| Path                   | Page                                   | Status                                                                |
| ---------------------- | -------------------------------------- | --------------------------------------------------------------------- |
| `/`                    | `DashboardPage`                        | done                                                                  |
| `/cases`               | `CasesPage` (reference implementation) | done                                                                  |
| `/cases/new`           | `NewCasePage`                          | placeholder in `pages/placeholders.tsx`                               |
| `/cases/:caseId`       | `WorkspacePage`                        | placeholder                                                           |
| `/cases/:caseId/runs`  | `RunHistoryPage`                       | done (`pages/runs/RunHistoryPage.tsx`)                                |
| `/runs`                | `RunsPage`                             | done (`pages/runs/RunsPage.tsx`, uses `GET /runs`)                    |
| `/runs/:runId/report`  | `ReportPage`                           | done (`pages/report/ReportPage.tsx`)                                  |
| `/policies`            | `PoliciesPage`                         | placeholder                                                           |
| `/policies/:versionId` | `PolicyDetailPage`                     | placeholder                                                           |
| `*`                    | `NotFoundPage`                         | done                                                                  |

- State that should be linkable lives in the URL (`useSearchParams`), e.g. `/cases?run=awaiting_review`.
- Breadcrumbs: set `handle: { crumb: 'Label' }` on a route for a static label; call
  `useCrumb(label)` (from `@/lib/breadcrumbs`) in a page for a dynamic one. Everything under
  `/cases/:caseId/*` already gets the case's synthetic ref via `CaseLayout`.
- Errors thrown while rendering are caught by `RouteError` (the shell's `errorElement`).

### Adding a page

1. Create `src/pages/FooPage.tsx` exporting `FooPage`. Start with `<PageHeader title=... />`.
2. Replace the placeholder export (or add a route) in `src/routes.tsx` with a `handle.crumb`.
3. Top-level destination? Add it to `NAV` in `components/AppShell.tsx`.
4. Fetch with hooks from `@/api`; show `Skeleton`/`ErrorState`/`EmptyState` for the three non-happy states.
5. Add a test in `src/pages/__tests__/FooPage.test.tsx` using `renderRoutes` + MSW (see `CasesPage.test.tsx`).

When you replace a placeholder, move the page into its own file and delete its export from
`pages/placeholders.tsx`.

## Data-fetching convention

- **Server state = TanStack Query. No other store.** Local UI state = `useState`; shareable state = URL.
- Components never call `fetch` or `api.GET` directly. They use **hooks from `src/api/hooks/*.ts`**
  (all endpoints in the contract already have one):

| Hook                                                                                    | Endpoint                                                                          |
| --------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------- |
| `useHealth()`                                                                           | `GET /health` (503 returns the body, status `degraded`)                           |
| `usePolicyVersions()` / `usePolicyVersion(id)` / `useReviewPolicyVersion(id)`           | `GET /policy-versions`, `GET /policy-versions/{id}`, `POST .../review`            |
| `useCases({limit,offset})`                                                              | `GET /cases` (items carry `document_counts` and `latest_run`)                     |
| `useCase(id)` / `useCaseDocuments(id)`                                                  | `GET /cases/{id}` / `GET /cases/{id}/documents`                                   |
| `useCreateCase()` / `useUploadDocuments(caseId)`                                        | `POST /cases` / `POST /cases/{id}/documents` (multipart)                          |
| `useDocumentSegments(docId)`                                                            | `GET /documents/{id}/segments`                                                    |
| `useCaseRuns(caseId)` / `useRun(runId)` / `useStartRun(caseId)`                         | `GET /cases/{id}/runs`, `GET /runs/{id}`, `POST /cases/{id}/runs`                 |
| `useRunReviews(runId)` / `useCreateReview(runId)` / `useResumeRun(runId)`               | `GET /runs/{id}/reviews`, `POST /findings/{id}/reviews`, `POST /runs/{id}/resume` |
| `useReportSnapshots(runId)` / `useReportJson` / `useReportHtml` / `reportDownloadUrl()` | `GET /runs/{id}/reports`, `GET /runs/{id}/report?format=`                         |

- **Polling:** `useRun` and `useCaseRuns` poll every 2s while the run is `queued`, `running` or
  `finalizing`, and stop at `awaiting_review` or any terminal status (`isRunActive` in `lib/status.ts`).
  After an accepted `useResumeRun`, `useRun` keeps polling (up to 2 minutes) until the status leaves
  `awaiting_review`. Any status change seen by `useRun` invalidates the case runs, cases, stats and
  runs lists, so no page needs its own refresh logic.
- **Query keys** come only from `keys` in `src/api/keys.ts` (`[resource, scope, params]`). Mutation hooks
  already invalidate the right keys; when you add a mutation, invalidate via `keys.*`.
- **Idempotency:** `POST` run/review/resume take client keys. Create ONE per user intent with
  `newKey('review')` (`lib/ids.ts`) and reuse it for retries.
- Add a new endpoint: regenerate the schema, add a hook in the matching `hooks/*.ts` using
  `call(api.GET('/path', {...}))`, add a key.
- Report JSON is untyped in the contract (`application/json` without a schema): treat as `Record<string, unknown>`.
  HTML reports must be shown in a **sandboxed iframe** (`sandbox=""`, `srcDoc`), never injected into the page.

### Error handling

Every failure becomes an `ApiError` (`src/api/errors.ts`): `status`, `code`, `message`, `details`.
It parses the API envelope `{"error":{"code","message","details"}}`, FastAPI `422 {"detail":[...]}`
(joined into `field: message; ...`, code `validation_error`) and network failures (`status 0`,
`API_UNREACHABLE` / `API_TIMEOUT`).

- Queries: render `<ErrorState error={q.error} onRetry={() => q.refetch()} />`.
- Mutations: `onError: (e) => toast.error(isApiError(e) ? e.message : 'Unexpected error')`, and surface
  422 messages next to the form. Codes seen in the API include `validation_error`, `not_found`.
- 4xx are never retried by the QueryClient; 5xx/network retry once.

## Component catalogue (`src/components`)

| Component                                     | Use it for                                                                                                                                                                                                                                            |
| --------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `AppShell`                                    | Chrome: collapsible sidebar, breadcrumb top bar, environment badge, health dot, theme toggle, synthetic-data footer, skip link. Already wired in `routes.tsx`.                                                                                        |
| `PageHeader`                                  | First element of every page: `title`, `description`, `actions` (primary last), `eyebrow`. Renders the `<h1>`.                                                                                                                                         |
| `StatusBadge`                                 | The ONLY way to show a status: `<StatusBadge kind="finding" value="supported" />`. Kinds: `finding run review processing policy scope marker upload`. Icon + text + tone + tooltip meaning.                                                           |
| `DataTable`                                   | Any list: sorting, `/`-to-search, column visibility, pagination, skeleton, empty, filtered-empty, error. Pass `columns` (TanStack `ColumnDef`, with `meta.label` / `meta.className`), `data`, `isLoading`, `error`, `toolbar`, `empty`, `onRowClick`. |
| `FilterSelect`                                | Toolbar dropdown for DataTable filters (`''` = all). Keep filter state in the URL.                                                                                                                                                                    |
| `StatCard` / `StatGrid` / `StatCardSkeleton`  | KPI row (1/2/4 columns). `to` makes a card a link.                                                                                                                                                                                                    |
| `EmptyState`                                  | "Nothing here yet" + next action.                                                                                                                                                                                                                     |
| `ErrorState`                                  | Renders an `ApiError` (code, message, HTTP status) with retry; special "API unreachable" variant.                                                                                                                                                     |
| `TableSkeleton` `CardSkeleton` `PageSkeleton` | Loading placeholders (`role=status`). Prefer these to spinners.                                                                                                                                                                                       |
| `CopyableId`                                  | Monospace id/hash, truncated, tooltip with full value, copy button with aria-live.                                                                                                                                                                    |
| `Timestamp`                                   | Relative time + absolute local time tooltip, semantic `<time>`.                                                                                                                                                                                       |
| `ConfirmDialog`                               | Confirm append-only / destructive actions (cancel run, reject policy). Async `onConfirm`; extra form content as `children`.                                                                                                                           |
| `Toaster`                                     | Mounted once. Use `import { toast } from 'sonner'`.                                                                                                                                                                                                   |
| `Kbd`                                         | Keyboard hint chip.                                                                                                                                                                                                                                   |
| `QuoteHighlight`                              | Segment text with a `<mark>` over `[char_start, char_end)`. React text nodes only, so HTML-escaped by construction; **never use `dangerouslySetInnerHTML`** (an ESLint rule forbids it). Falls back to searching `quote` if offsets are invalid.      |
| `EnvironmentBadge` `HealthDot` `ThemeToggle`  | Shell pieces; reusable.                                                                                                                                                                                                                               |
| `PlaceholderPage` `RouteError`                | Temporary pages / router error boundary.                                                                                                                                                                                                              |

shadcn primitives in `components/ui/` (Button, Card, Input, Textarea, Label, Select, Checkbox, Tabs,
Dialog, DropdownMenu, Tooltip, Table, Badge, Separator, Skeleton) are hand-maintained in the shadcn
style (Radix + `cn` + CVA). Need another (Popover, Sheet, Accordion...)? Add it in the same style,
importing from `radix-ui`, or run `npx shadcn@latest add <name>` (config is not set up; copy the
generated file into `components/ui/` and fix imports).

## Status module

`src/lib/status.ts` is the one source of truth: label, lucide icon, tone and plain-language
description for every status value of every kind, plus `isRunActive`. To add or rename a status,
edit it there and nothing else. Finding statuses map exactly to the PRD:

supported (green, CheckCircle2) · insufficient (amber, AlertTriangle) · not_found (slate, SearchX) ·
conflicting (red, GitCompareArrows) · needs_review (violet, HelpCircle) · not_applicable (muted, MinusCircle).

Tones are CSS tokens (`--tone-*-bg|fg|bd` in `index.css`), tuned for WCAG AA in both themes.

## Design rules

- **Density:** base font 14px, tables 13px, controls 32-36px high. Enterprise-dense, not airy.
- **Spacing scale:** Tailwind 4/8-based steps only: `gap-2` (8) inside controls, `gap-4` (16) between
  cards, `px-5 py-4` card padding, `mb-6` after `PageHeader`, `space-y-6` between page sections.
- **Max width** 1400px, centred; pages are a stack of `Card`s / `DataTable`s.
- **Colour:** never hard-code colours. Use tokens (`bg-card`, `text-muted-foreground`, `border`,
  `text-primary`) and tones. One accent (indigo). Status colour is ALWAYS icon + text.
- **Typography:** Inter; numbers in tables/KPIs use tabular figures (`tabular` class or inside `<table>`);
  ids/hashes/refs in monospace (`font-mono`, `CopyableId`).
- **When to use what:** list -> `DataTable`; single record summary -> `Card` + `<dl>`; KPI -> `StatCard`;
  destructive/append-only action -> `ConfirmDialog`; transient result -> `toast`; blocking problem inline -> `ErrorState`.
- **Primary action** is a single default `Button` at the right of `PageHeader`; secondary are `outline`.
- Wording: say "documentation checks", never "approval likelihood"; uncertainty is explicit text
  ("Needs review"), never a percentage.

## Accessibility checklist (WCAG AA)

- [ ] One `<h1>` per page (via `PageHeader`); headings in order.
- [ ] Landmarks: `header`, `nav` (labelled), `main#main` (skip link target), `footer`.
- [ ] Every control reachable and operable by keyboard; visible focus ring (global `:focus-visible`).
- [ ] Status is icon + text, never colour alone (`StatusBadge`); icons are `aria-hidden`.
- [ ] Icon-only buttons have `aria-label`. Inputs have `<Label htmlFor>`; errors tied with `aria-invalid` + text.
- [ ] Tables have a `caption` (aria-label) and `scope="col"`; sortable headers expose `aria-sort`.
- [ ] Dynamic updates (copy, counts, polling status) use `aria-live="polite"`.
- [ ] Dialogs use Radix (focus trap, Esc, return focus). Do not build modals by hand.
- [ ] Respect `prefers-reduced-motion` (global CSS) and test both themes for contrast.
- [ ] Document text is rendered as text (React nodes); HTML reports only in sandboxed iframes.

## Testing

Vitest + Testing Library + MSW. `src/test/handlers.ts` mocks the default contract
(`/api/health`, `/api/policy-versions`, `/api/cases`) with synthetic fixtures from `src/test/fixtures.ts`;
override per test with `server.use(http.get('*/api/...', ...))`. Unhandled requests **fail** the
test, so mock every endpoint a page touches. Render with `renderRoutes(routes, [initialUrl])`
(providers + memory router + fresh QueryClient).

## Known gaps / notes

- `@tanstack/react-table` is pinned to 8.21.3 (v9 is still a new major).

## Runs, history and report

Backend additions these screens rely on (all additive, in `src/priorauth/api/routes/`):

| Endpoint | Hook | Notes |
| --- | --- | --- |
| `GET /runs?limit&offset&status&review_status&case_id` | `useRuns(params)` | Newest first; each item carries `synthetic_patient_ref`, `model_id`, stage, error code, timestamps. Filters are server-side. |
| `GET /stats` | `useStats()` | Exact counts: cases, runs by status (zero-filled), latest run per case by status / review status, cases without runs, open review count. Polls every 15 s. |
| `GET /health` | `useHealth()` | Now also `llm_model` (configured model id in llm mode, otherwise `null`; never a secret). |

- **Runs** (`/runs`): `DataTable` of every run. Status and review filters live in the URL
  (`/runs?status=awaiting_review`, optional `case=<id>`); a row opens `/cases/:caseId?run=:runId`.
  It fetches the newest 100 matching runs and says so when more exist.
- **Run history** (`/cases/:caseId/runs`, FR-23): vertical timeline, one card per immutable run
  (newest expanded). Each card shows status/review chips, timings, mode, model, pipeline version,
  config hash, error code and detail, the **input manifest** with a diff against the previous run
  (added / changed / removed / unchanged, matched by SHA-256 then filename), a **stage timeline**
  folded from `stages` events (duration, retries, warnings, LLM calls, key counts) and **usage**
  (calls, cache hits, tokens, FR-28). `useCaseRunDetails(caseId)` shares cache entries with `useRun`.
  Pure helpers (`diffManifests`, `buildStageRows`, `summarizeUsage`) are in `components/runs/runUtils.ts`.
- **Report** (`/runs/:runId/report`, FR-26 to FR-28): a snapshot selector (`?view=reviewed-3`,
  `original-0` or `draft`; `?format=json` for the JSON tab), a metadata and integrity panel, the
  HTML report in `<iframe sandbox="" srcDoc>` (side padding is added to the preview string only;
  stored bytes are never changed), Download JSON / HTML links, and Print. A **draft banner** shows
  whenever no reviewed snapshot exists. Print uses a throwaway frame with
  `sandbox="allow-modals allow-same-origin"` (no `allow-scripts`, so nothing in the report can run).
- **Integrity check:** `useReportDigest` re-downloads the exact bytes, hashes them with WebCrypto
  and compares the result with the stored `content_hash` (from `GET /runs/{id}/reports`) and the
  served `X-Content-SHA256` header. Live drafts have no stored hash, which the panel says plainly.
  The embedded `content_sha256` inside the JSON is a different, inner hash and is shown separately.
- **Dashboard** KPIs come from `GET /stats` (exact, not capped at 100 cases). "Needs review" lists
  runs awaiting review (newest first, with how long they have waited) and "Runs by status" is a
  proportional bar with an exact, linked legend. The System card shows the model id in llm mode.

### Docker and CI

`web/Dockerfile` is multi-stage (Node 24 build, then `nginx:alpine`). `docker/nginx.conf` serves the
SPA with an `index.html` fallback, proxies `/api/` to `http://api:8000/` with the prefix stripped,
gzips text assets, caches `/assets/*` as immutable, and sets security headers (CSP, `nosniff`,
frame deny, no-referrer). In compose it is the `web` service of the `full` profile on
`127.0.0.1:3000` (`WEB_HOST_PORT` overrides), starting after the API is healthy. CI runs a separate
`web` job: `npm ci`, typecheck, lint, test, build.

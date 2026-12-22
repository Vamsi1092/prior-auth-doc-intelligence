# 0013. A React frontend replaces the Streamlit UI

- **Status:** Accepted (2026-12-22). Supersedes the frontend choice in plan §3.3 and milestone M7.

## Context

The plan chose Streamlit for speed and to avoid a JavaScript toolchain. React was rejected as "doubling the stack for little gain". M7 delivered all six screens in Streamlit, and they work. When the product owner reviewed them in a browser, they rejected the result as not credible for an enterprise application. Streamlit's fixed widgets, whole-page reruns and limited layout control cap how far the UI can go. The most important screen suffers most: reviewing a finding next to its evidence in the source document.

## Decision

Build the frontend in React, in `web/`:

- **Toolchain:** Vite, React 19 and TypeScript (strict).
- **UI components:** Tailwind CSS and shadcn/ui (Radix primitives).
- **Data:** TanStack Query for server state, with API types generated from the backend's OpenAPI schema.
- **Testing:** Vitest, Testing Library and MSW.

The UI still talks to the API over HTTP only. In development a Vite proxy forwards `/api` to the API, so no CORS change is needed. The Streamlit UI stays until the React app covers every screen, and is then retired.

## Consequences

- The project now has a Node toolchain (`npm`, a lockfile, its own lint and test steps). CI and Docker gain a frontend build.
- Generated API types make UI-to-API drift a type error instead of a runtime surprise.
- The review workspace can show the checklist next to the document, with the cited quote highlighted in place. Streamlit could not do this well.
- The trade-off the plan named still holds: more stack to maintain. The product owner judged the UI quality worth it.
- Streamlit is retired (2026-12-22): `ui/`, its tests, `.streamlit/`, the `ui` dependency group and the `ui` Docker Compose service are removed. The `web` service (http://127.0.0.1:3000) replaces it.

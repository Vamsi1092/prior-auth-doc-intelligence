// Placeholder: the owning work package replaces this file's exports (keep the names).
import { PlaceholderPage } from '@/components'

export const RunHistoryPage = () => (
  <PlaceholderPage
    title="Run history"
    description="Immutable runs for this case and the exact inputs each used."
    plan="Will compose useCaseRuns and useRun (manifest, stages)."
  />
)

export const RunsPage = () => (
  <PlaceholderPage
    title="Runs"
    description="Run activity across cases."
    plan="There is no GET /runs endpoint yet; this view can be derived from useCases().latest_run, linking to /cases/:id/runs."
  />
)

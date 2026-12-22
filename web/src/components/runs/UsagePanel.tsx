import { Database, Gauge, Sparkles, Timer } from 'lucide-react'
import { summarizeUsage, formatDuration } from './runUtils'

/** Token / call / cache-hit usage (FR-28). Demo runs show zeros honestly. */
export function UsagePanel({ usage }: { usage: Record<string, unknown> }) {
  const u = summarizeUsage(usage)
  const items = [
    { label: 'LLM calls', value: u.llmCalls, Icon: Sparkles },
    { label: 'Cache hits', value: u.cacheHits, Icon: Database },
    { label: 'Input tokens', value: u.inputTokens.toLocaleString('en'), Icon: Gauge },
    { label: 'Output tokens', value: u.outputTokens.toLocaleString('en'), Icon: Gauge },
    { label: 'Call time', value: formatDuration(u.callMs), Icon: Timer },
  ]
  return (
    <section aria-label="Usage">
      <h4 className="mb-2 text-[13px] font-semibold">Usage</h4>
      <dl className="grid grid-cols-2 gap-2 sm:grid-cols-5">
        {items.map(({ label, value, Icon }) => (
          <div key={label} className="bg-muted/40 rounded-lg border px-3 py-2">
            <dt className="text-muted-foreground flex items-center gap-1.5 text-xs">
              <Icon className="size-3.5" aria-hidden="true" />
              {label}
            </dt>
            <dd className="tabular mt-0.5 text-base font-semibold">{value}</dd>
          </div>
        ))}
      </dl>
    </section>
  )
}

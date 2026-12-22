import { StatusBadge } from '@/components'
import { TONE_CLASSES } from '@/lib/status'
import { cn } from '@/lib/utils'
import { formatValue, humanizeKey, outcomeMeta, reasonLabel, ruleLabel } from './model'

type Json = Record<string, unknown>
const isObj = (v: unknown): v is Json => !!v && typeof v === 'object' && !Array.isArray(v)

/** Fact keys rendered as dedicated columns; everything else goes to the "Details" cell. */
const FACT_CORE = new Set(['fact_id', 'outcome', 'reason', 'negated'])

function formatFactDetail(k: string, v: unknown): string | null {
  if (v === null || v === undefined) return null
  if (k === 'duration_value') return null // combined with duration_unit below
  if (k === 'duration_unit') return null
  if (k === 'meets_minimum') return v ? 'meets minimum' : 'below minimum'
  if (k === 'date_text_present') return null
  return `${humanizeKey(k)}: ${formatValue(v)}`
}

function factDetails(fact: Json): string[] {
  const out: string[] = []
  if (fact.duration_value != null && fact.duration_unit != null) {
    const days = fact.duration_days != null ? ` (${formatValue(fact.duration_days)} days)` : ''
    out.push(
      `Duration: ${formatValue(fact.duration_value)} ${formatValue(fact.duration_unit)}s${days}`,
    )
  }
  for (const [k, v] of Object.entries(fact)) {
    if (FACT_CORE.has(k) || k === 'duration_days') continue
    const s = formatFactDetail(k, v)
    if (s) out.push(s)
  }
  if (fact.negated === true) out.push('Negated in the document')
  return out
}

function OutcomeChip({ outcome }: { outcome: string }) {
  const m = outcomeMeta(outcome)
  return (
    <span
      className={cn(
        'inline-flex items-center rounded-md border px-1.5 py-0.5 text-[11px] font-medium whitespace-nowrap',
        TONE_CLASSES[m.tone],
      )}
    >
      {m.label}
    </span>
  )
}

function ParamList({ params }: { params: Json }) {
  const entries = Object.entries(params)
  if (entries.length === 0) return null
  return (
    <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 text-xs">
      {entries.map(([k, v]) => (
        <div key={k} className="contents">
          <dt className="text-muted-foreground">{humanizeKey(k)}</dt>
          <dd className="font-mono break-words">{formatValue(v)}</dd>
        </div>
      ))}
    </dl>
  )
}

function Block({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <div className="space-y-1.5">
      <h4 className="text-muted-foreground text-[11px] font-semibold tracking-wide uppercase">
        {title}
      </h4>
      {children}
    </div>
  )
}

interface CalculationViewProps {
  details: Json
  /** Child requirement keys are clickable in group results. */
  onSelectKey?: (key: string) => void
}

/** Human-readable rendering of `calculation_details` (never a raw JSON blob). */
export function CalculationView({ details, onSelectKey }: CalculationViewProps) {
  const kind = typeof details.kind === 'string' ? details.kind : 'unknown'
  const rule = typeof details.rule === 'string' ? details.rule : kind
  const params = isObj(details.params) ? details.params : {}
  const facts = Array.isArray(details.facts) ? details.facts.filter(isObj) : []
  const coverage = isObj(details.coverage) ? details.coverage : null
  const children = isObj(details.children) ? (details.children as Record<string, string>) : null

  return (
    <div className="space-y-4">
      <Block title="Rule">
        <p className="text-[13px] font-medium">{ruleLabel(rule)}</p>
        <p className="text-muted-foreground font-mono text-[11px]">{rule}</p>
      </Block>

      {kind === 'applicability' && (
        <Block title="Applicability">
          <p className="text-[13px]">
            {details.applies
              ? 'This pathway applies to the case.'
              : 'This pathway does not apply to the case.'}
          </p>
          <ParamList
            params={{
              case_value: details.case_value,
              ...(isObj(details.condition) ? { required: details.condition.equals } : {}),
            }}
          />
        </Block>
      )}

      {kind === 'all' && details.rule === 'inherited_from_gate' && (
        <p className="text-muted-foreground text-[13px]">
          Not evaluated separately: this group inherits its result from gate{' '}
          <span className="font-mono">{String(details.gate)}</span>.
        </p>
      )}

      {children && (
        <Block title="Child requirements">
          <ul className="divide-y rounded-md border">
            {Object.entries(children).map(([key, status]) => (
              <li key={key} className="flex items-center justify-between gap-3 px-3 py-1.5">
                {onSelectKey ? (
                  <button
                    type="button"
                    onClick={() => onSelectKey(key)}
                    className="text-primary font-mono text-xs font-medium hover:underline"
                  >
                    {key}
                  </button>
                ) : (
                  <span className="font-mono text-xs font-medium">{key}</span>
                )}
                <StatusBadge kind="finding" value={status} compact />
              </li>
            ))}
          </ul>
        </Block>
      )}

      {kind === 'leaf' && (
        <>
          {Object.keys(params).length > 0 && (
            <Block title="Parameters">
              <ParamList
                params={
                  details.order_laterality
                    ? { ...params, order_laterality: details.order_laterality }
                    : params
                }
              />
            </Block>
          )}
          <Block title={`Facts considered (${facts.length})`}>
            {facts.length === 0 ? (
              <p className="text-muted-foreground text-[13px]">
                No extracted fact matched this requirement.
              </p>
            ) : (
              <div className="overflow-x-auto rounded-md border">
                <table className="w-full text-left text-xs">
                  <caption className="sr-only">Facts considered by the rule</caption>
                  <thead className="bg-muted/50 text-muted-foreground">
                    <tr>
                      <th scope="col" className="px-3 py-1.5 font-medium">
                        Fact
                      </th>
                      <th scope="col" className="px-3 py-1.5 font-medium">
                        Outcome
                      </th>
                      <th scope="col" className="px-3 py-1.5 font-medium">
                        Reason
                      </th>
                      <th scope="col" className="px-3 py-1.5 font-medium">
                        Details
                      </th>
                    </tr>
                  </thead>
                  <tbody className="divide-y">
                    {facts.map((f, i) => {
                      const detail = factDetails(f)
                      return (
                        <tr key={`${String(f.fact_id)}-${i}`} className="align-top">
                          <td className="px-3 py-2 font-mono font-medium">
                            {String(f.fact_id ?? '—')}
                          </td>
                          <td className="px-3 py-2">
                            <OutcomeChip outcome={String(f.outcome ?? 'unknown')} />
                          </td>
                          <td className="px-3 py-2">{reasonLabel(String(f.reason ?? ''))}</td>
                          <td className="text-muted-foreground px-3 py-2">
                            {detail.length === 0 ? '—' : detail.map((d) => <div key={d}>{d}</div>)}
                          </td>
                        </tr>
                      )
                    })}
                  </tbody>
                </table>
              </div>
            )}
            {details.durations_summed === false && (
              <p className="text-muted-foreground text-[11px]">
                Durations are never added together or inferred from the time between notes.
              </p>
            )}
          </Block>
        </>
      )}

      {coverage && (
        <Block title="Coverage note">
          <p className="text-[13px]">
            {coverage.status_changed
              ? `Status changed from ${formatValue(coverage.original_status).replace(/_/g, ' ')} because documents could not be read.`
              : 'Document coverage did not change this status.'}
          </p>
          {Array.isArray(coverage.unreadable_documents) &&
            coverage.unreadable_documents.length > 0 && (
              <p className="text-muted-foreground text-xs">
                Unreadable:{' '}
                <span className="font-mono">
                  {(coverage.unreadable_documents as string[]).join(', ')}
                </span>
              </p>
            )}
        </Block>
      )}

      <details className="group text-xs">
        <summary className="text-muted-foreground hover:text-foreground w-fit cursor-pointer rounded font-medium select-none">
          Raw calculation details (JSON)
        </summary>
        <pre className="bg-muted mt-2 max-h-72 overflow-auto rounded-md p-3 font-mono text-[11px] leading-relaxed whitespace-pre-wrap break-words">
          {JSON.stringify(details, null, 2)}
        </pre>
      </details>
    </div>
  )
}

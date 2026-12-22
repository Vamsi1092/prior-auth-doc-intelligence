import { AlertTriangle, Info, Lock, ShieldCheck } from 'lucide-react'
import { Link } from 'react-router'
import { usePolicyVersion, type PolicyVersionSummary } from '@/api'
import { ErrorState } from '@/components/ErrorState'
import { StatusBadge } from '@/components/StatusBadge'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Skeleton } from '@/components/ui/skeleton'
import { procedureLabel } from '@/lib/labels'
import { TONE_CLASSES } from '@/lib/status'
import { cn } from '@/lib/utils'
import {
  LATERALITY_CHOICES,
  normalizeRef,
  PATHWAY_CHOICES,
  type CaseFormValues,
  type FieldErrors,
} from './model'

interface Props {
  values: CaseFormValues
  errors: FieldErrors
  formErrors: string[]
  onChange: (patch: Partial<CaseFormValues>) => void
  policies: {
    data?: PolicyVersionSummary[]
    isLoading: boolean
    error: unknown
    refetch: () => void
  }
  /** The case already exists: details can no longer change (the API has no update endpoint). */
  locked: boolean
}

function FieldError({ id, message }: { id: string; message?: string }) {
  if (!message) return null
  return (
    <p id={id} role="alert" className="text-destructive flex items-start gap-1.5 text-[13px]">
      <AlertTriangle className="mt-0.5 size-3.5 shrink-0" aria-hidden="true" />
      {message}
    </p>
  )
}

/** Card-style radio: native input (keyboard + screen reader free), styled via :has(:checked). */
function ChoiceCard({
  name,
  value,
  checked,
  onChange,
  id,
  invalid,
  describedBy,
  children,
  className,
}: {
  name: string
  value: string
  checked: boolean
  onChange: () => void
  id?: string
  invalid?: boolean
  describedBy?: string
  children: React.ReactNode
  className?: string
}) {
  return (
    <label
      className={cn(
        'bg-card hover:bg-accent/40 has-[:checked]:border-primary has-[:checked]:bg-accent/60 has-[:focus-visible]:ring-ring/50 relative flex cursor-pointer gap-3 rounded-lg border p-3.5 transition-colors has-[:focus-visible]:ring-[3px] has-[:disabled]:cursor-not-allowed has-[:disabled]:opacity-70',
        invalid && 'border-destructive',
        className,
      )}
    >
      <input
        type="radio"
        id={id}
        name={name}
        value={value}
        checked={checked}
        onChange={onChange}
        aria-invalid={invalid || undefined}
        aria-describedby={describedBy}
        className="accent-primary mt-0.5 size-4 shrink-0"
      />
      {children}
    </label>
  )
}

export function DetailsStep({ values, errors, formErrors, onChange, policies, locked }: Props) {
  const confirmed = (policies.data ?? []).filter((p) => p.review_status === 'confirmed')
  const policy = usePolicyVersion(values.policyVersionId || undefined)
  const supported = (policy.data?.scope as { supported_pathways?: string[] } | undefined)
    ?.supported_pathways
  const outOfScope = !!values.pathway && !!supported && !supported.includes(values.pathway)
  const inScope = !!values.pathway && !!supported && supported.includes(values.pathway)

  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-base">Case details</CardTitle>
        <CardDescription>
          All fields are required. Use synthetic data only; real patient information must never be
          entered.
        </CardDescription>
      </CardHeader>
      <CardContent>
        {locked && (
          <div
            className={cn(
              'mb-5 flex items-start gap-3 rounded-lg border p-3.5 text-[13px]',
              TONE_CLASSES.slate,
            )}
          >
            <Lock className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
            <p>
              The case has been created, so its details are now fixed. To use different details,
              start a new case.
            </p>
          </div>
        )}
        {formErrors.length > 0 && (
          <div
            role="alert"
            className={cn('mb-5 rounded-lg border p-3.5 text-[13px]', TONE_CLASSES.red)}
          >
            <p className="font-semibold">The case was not created</p>
            <ul className="mt-1 list-disc pl-5">
              {formErrors.map((e) => (
                <li key={e}>{e}</li>
              ))}
            </ul>
          </div>
        )}

        <fieldset disabled={locked} className="space-y-6 border-0 p-0">
          <legend className="sr-only">Case details</legend>

          {/* Patient ref + request date */}
          <div className="grid gap-5 md:grid-cols-2">
            <div className="space-y-1.5">
              <Label htmlFor="intake-ref">Synthetic patient reference</Label>
              <Input
                id="intake-ref"
                value={values.ref}
                onChange={(e) => onChange({ ref: normalizeRef(e.target.value) })}
                placeholder="SYN-0101"
                autoComplete="off"
                spellCheck={false}
                maxLength={40}
                aria-invalid={!!errors.ref}
                aria-describedby={errors.ref ? 'intake-ref-error' : 'intake-ref-hint'}
                className="font-mono"
              />
              {errors.ref ? (
                <FieldError id="intake-ref-error" message={errors.ref} />
              ) : (
                <p id="intake-ref-hint" className="text-muted-foreground text-xs">
                  Starts with <code>SYN-</code>, then 3 to 32 capital letters, digits or hyphens.
                  Capitalised automatically.
                </p>
              )}
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="intake-requestDate">Request date</Label>
              <Input
                id="intake-requestDate"
                type="date"
                value={values.requestDate}
                onChange={(e) => onChange({ requestDate: e.target.value })}
                aria-invalid={!!errors.requestDate}
                aria-describedby={errors.requestDate ? 'intake-date-error' : 'intake-date-hint'}
                className="tabular"
              />
              {errors.requestDate ? (
                <FieldError id="intake-date-error" message={errors.requestDate} />
              ) : (
                <p id="intake-date-hint" className="text-muted-foreground text-xs">
                  Date of the imaging request. The X-ray recency window is counted back from it.
                </p>
              )}
            </div>
          </div>

          {/* Procedure + laterality */}
          <div className="grid gap-5 md:grid-cols-2">
            <div className="space-y-1.5">
              <Label htmlFor="intake-procedure">Procedure</Label>
              <Input
                id="intake-procedure"
                value={procedureLabel('knee_mri')}
                readOnly
                aria-describedby="intake-procedure-hint"
              />
              <p id="intake-procedure-hint" className="text-muted-foreground text-xs">
                Knee MRI is the only procedure supported.
              </p>
            </div>
            <div className="space-y-1.5">
              <span id="intake-laterality-label" className="text-[13px] leading-none font-medium">
                Order laterality
              </span>
              <div
                role="radiogroup"
                aria-labelledby="intake-laterality-label"
                aria-describedby={errors.laterality ? 'intake-laterality-error' : undefined}
                className="bg-muted grid grid-cols-3 gap-1 rounded-lg border p-1"
              >
                {LATERALITY_CHOICES.map((c, i) => (
                  <label
                    key={c.value}
                    className={cn(
                      'has-[:focus-visible]:ring-ring/50 flex h-8 cursor-pointer items-center justify-center rounded-md text-[13px] font-medium transition-colors has-[:focus-visible]:ring-[3px]',
                      values.laterality === c.value
                        ? 'bg-card text-primary shadow-xs ring-1 ring-black/5'
                        : 'text-muted-foreground hover:text-foreground',
                    )}
                  >
                    <input
                      type="radio"
                      name="laterality"
                      id={i === 0 ? 'intake-laterality' : undefined}
                      value={c.value}
                      checked={values.laterality === c.value}
                      onChange={() => onChange({ laterality: c.value })}
                      aria-invalid={!!errors.laterality || undefined}
                      className="sr-only"
                    />
                    {c.label}
                  </label>
                ))}
              </div>
              {errors.laterality ? (
                <FieldError id="intake-laterality-error" message={errors.laterality} />
              ) : (
                <p className="text-muted-foreground text-xs">
                  The side written on the imaging order.
                </p>
              )}
            </div>
          </div>

          {/* Policy version */}
          <div className="space-y-2">
            <div>
              <span id="intake-policy-label" className="text-[13px] leading-none font-medium">
                Policy version
              </span>
              <p className="text-muted-foreground mt-1 text-xs">
                Only versions confirmed by a person can be used for analysis.
              </p>
            </div>
            {policies.isLoading ? (
              <div role="status" aria-label="Loading policy versions" className="space-y-2">
                <Skeleton className="h-14 w-full" />
              </div>
            ) : policies.error ? (
              <ErrorState
                error={policies.error}
                title="Could not load policy versions"
                onRetry={policies.refetch}
                className="rounded-lg border py-8"
              />
            ) : confirmed.length === 0 ? (
              <div
                className={cn('flex gap-3 rounded-lg border p-3.5 text-[13px]', TONE_CLASSES.amber)}
              >
                <Info className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
                <p>
                  No confirmed policy version exists, so a case cannot be analysed yet.{' '}
                  <Link to="/policies" className="font-semibold underline">
                    Review and confirm a version
                  </Link>
                  .
                </p>
              </div>
            ) : (
              <div
                role="radiogroup"
                aria-labelledby="intake-policy-label"
                className="grid gap-2 md:grid-cols-2"
              >
                {confirmed.map((p, i) => (
                  <ChoiceCard
                    key={p.id}
                    name="policy"
                    value={p.id}
                    id={i === 0 ? 'intake-policyVersionId' : undefined}
                    checked={values.policyVersionId === p.id}
                    onChange={() => onChange({ policyVersionId: p.id })}
                    invalid={!!errors.policyVersionId}
                  >
                    <span className="min-w-0 flex-1 space-y-1">
                      <span className="flex flex-wrap items-center gap-2">
                        <span className="font-mono text-xs font-semibold">{p.policy_number}</span>
                        <span className="bg-muted rounded border px-1.5 text-xs font-medium tabular">
                          v{p.version}
                        </span>
                        <StatusBadge kind="policy" value={p.review_status} compact />
                      </span>
                      <span className="block text-[13px] font-medium">{p.title}</span>
                      <span className="text-muted-foreground block text-xs">{p.payer}</span>
                    </span>
                  </ChoiceCard>
                ))}
              </div>
            )}
            <FieldError id="intake-policy-error" message={errors.policyVersionId} />
          </div>

          {/* Pathway */}
          <div className="space-y-2">
            <div>
              <span id="intake-pathway-label" className="text-[13px] leading-none font-medium">
                Policy pathway
              </span>
              <p className="text-muted-foreground mt-1 text-xs">
                Which section of the policy the request falls under.
              </p>
            </div>
            <div
              role="radiogroup"
              aria-labelledby="intake-pathway-label"
              className="grid gap-2 md:grid-cols-2"
            >
              {PATHWAY_CHOICES.map((c, i) => {
                const blocked = !!supported && !supported.includes(c.value)
                return (
                  <ChoiceCard
                    key={c.value}
                    name="pathway"
                    value={c.value}
                    id={i === 0 ? 'intake-pathway' : undefined}
                    checked={values.pathway === c.value}
                    onChange={() => onChange({ pathway: c.value })}
                    invalid={!!errors.pathway}
                  >
                    <span className="min-w-0 flex-1 space-y-1">
                      <span className="flex flex-wrap items-center gap-2 text-[13px] font-semibold">
                        {c.title}
                        {blocked && (
                          <StatusBadge
                            kind="scope"
                            value="unsupported"
                            label="Not supported"
                            compact
                          />
                        )}
                      </span>
                      <span className="text-muted-foreground block text-xs leading-relaxed">
                        {c.blurb}
                      </span>
                    </span>
                  </ChoiceCard>
                )
              })}
            </div>
            <FieldError id="intake-pathway-error" message={errors.pathway} />

            {/* Live scope check (FR-09) */}
            {outOfScope && (
              <div
                role="alert"
                data-testid="scope-warning"
                className={cn(
                  'flex gap-3 rounded-lg border p-3.5 text-[13px]',
                  TONE_CLASSES.orange,
                )}
              >
                <AlertTriangle className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
                <div className="space-y-0.5">
                  <p className="font-semibold">Outside the supported scope</p>
                  <p>
                    This pathway is not supported by the selected policy version, so analysis will
                    be blocked with a clear message. You can still create the case, but pick a
                    supported pathway to get findings.
                  </p>
                </div>
              </div>
            )}
            {inScope && (
              <p
                data-testid="scope-ok"
                className="text-tone-green-fg flex items-center gap-1.5 text-[13px]"
              >
                <ShieldCheck className="size-4" aria-hidden="true" />
                In scope: the selected policy version supports this pathway.
              </p>
            )}
          </div>
        </fieldset>
      </CardContent>
    </Card>
  )
}

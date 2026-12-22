import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { ArrowLeft, ArrowRight, FolderOpen, Loader2, Play } from 'lucide-react'
import { Link, useNavigate } from 'react-router'
import { toast } from 'sonner'
import {
  isApiError,
  useCaseDocuments,
  useCreateCase,
  usePolicyVersions,
  useStartRun,
  useUploadDocuments,
  type CaseOut,
} from '@/api'
import { PageHeader } from '@/components'
import { DetailsStep } from '@/components/intake/DetailsStep'
import { DocumentsStep } from '@/components/intake/DocumentsStep'
import {
  FIELD_ORDER,
  mapServerErrors,
  toCasePayload,
  validateDetails,
  type CaseFormValues,
  type FieldErrors,
  type UploadItem,
} from '@/components/intake/model'
import { ReviewStep } from '@/components/intake/ReviewStep'
import { Stepper, type StepDef } from '@/components/intake/Stepper'
import { Button } from '@/components/ui/button'
import { newKey } from '@/lib/ids'

const STEPS: StepDef[] = [
  { id: 'details', title: 'Case details', hint: 'Reference, order and policy' },
  { id: 'documents', title: 'Documents', hint: 'Upload the packet' },
  { id: 'review', title: 'Review & start', hint: 'Confirm and analyse' },
]

const today = () => {
  const d = new Date()
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`
}

/** New case intake: 3-step wizard. State lives here so moving between steps never loses data. */
export function NewCasePage() {
  const navigate = useNavigate()
  const policies = usePolicyVersions()
  const createCase = useCreateCase()

  const [step, setStep] = useState(0)
  const [maxStep, setMaxStep] = useState(0)
  const [values, setValues] = useState<CaseFormValues>({
    ref: '',
    laterality: '',
    requestDate: today(),
    pathway: '',
    policyVersionId: '',
  })
  const [errors, setErrors] = useState<FieldErrors>({})
  const [formErrors, setFormErrors] = useState<string[]>([])
  const [created, setCreated] = useState<CaseOut | null>(null)
  const [items, setItems] = useState<UploadItem[]>([])
  const [focusReq, setFocusReq] = useState<{ id: string; n: number } | null>(null)

  const confirmed = useMemo(
    () =>
      (policies.data ?? [])
        .filter((p) => p.review_status === 'confirmed')
        .sort((a, b) => b.version - a.version),
    [policies.data],
  )
  // Pre-select the newest confirmed version, but never override the user's choice.
  const effective: CaseFormValues = {
    ...values,
    policyVersionId: values.policyVersionId || (confirmed[0]?.id ?? ''),
  }

  const caseId = created?.id ?? ''
  const upload = useUploadDocuments(caseId)
  const documents = useCaseDocuments(created?.id)
  const startRun = useStartRun(caseId)
  const runKey = useRef<string | null>(null)

  // Move keyboard focus to the first invalid field (after the error state has rendered).
  useEffect(() => {
    if (focusReq) document.getElementById(focusReq.id)?.focus()
  }, [focusReq])

  const patch = useCallback((p: Partial<CaseFormValues>) => {
    setValues((v) => ({ ...v, ...p }))
    setErrors((e) => {
      const next = { ...e }
      for (const k of Object.keys(p) as (keyof CaseFormValues)[]) delete next[k]
      return next
    })
    setFormErrors([])
  }, [])

  const showErrors = (errs: FieldErrors) => {
    setErrors(errs)
    const first = FIELD_ORDER.find((f) => errs[f])
    if (first) setFocusReq({ id: `intake-${first}`, n: Date.now() })
  }

  const goTo = (n: number) => {
    setStep(n)
    setMaxStep((m) => Math.max(m, n))
    document.querySelector('h1')?.scrollIntoView?.({ block: 'start' })
  }

  const submitDetails = async () => {
    if (created) return goTo(1)
    const errs = validateDetails(effective)
    if (Object.keys(errs).length) return showErrors(errs)
    setFormErrors([])
    try {
      const c = await createCase.mutateAsync(toCasePayload(effective))
      setCreated(c)
      goTo(1)
    } catch (e) {
      if (isApiError(e) && e.status === 422) {
        const { fields, form } = mapServerErrors(e.details)
        const hasFields = Object.keys(fields).length > 0
        setFormErrors(hasFields || form.length ? form : [e.message])
        if (hasFields) showErrors(fields)
      } else {
        setFormErrors([isApiError(e) ? e.message : 'Unexpected error. Please try again.'])
      }
    }
  }

  // ---- uploads: one request per file, strictly in order, so every file shows its own progress
  const queue = useRef<UploadItem[]>([])
  const pumping = useRef(false)
  const pump = async () => {
    if (pumping.current) return
    pumping.current = true
    try {
      while (queue.current.length) {
        const item = queue.current.shift()!
        const set = (p: Partial<UploadItem>) =>
          setItems((all) => all.map((i) => (i.id === item.id ? { ...i, ...p } : i)))
        set({ state: 'uploading', error: undefined })
        try {
          const res = await upload.mutateAsync([item.file])
          const outcome = res.outcomes[0]
          if (outcome) set({ state: 'done', outcome })
          else set({ state: 'error', error: 'The server returned no result for this file.' })
        } catch (e) {
          set({
            state: 'error',
            error: isApiError(e) ? e.message : 'The upload failed. Check your connection.',
          })
        }
      }
    } finally {
      pumping.current = false
    }
  }

  const addFiles = (files: File[]) => {
    const fresh: UploadItem[] = files.map((file) => ({
      id: `${file.name}-${crypto.randomUUID()}`,
      file,
      state: 'queued',
    }))
    queue.current.push(...fresh)
    setItems((all) => [...all, ...fresh])
    void pump()
  }
  const retry = (id: string) => {
    const item = items.find((i) => i.id === id)
    if (!item) return
    const again: UploadItem = { ...item, state: 'queued', error: undefined }
    queue.current.push(again)
    setItems((all) => all.map((i) => (i.id === id ? again : i)))
    void pump()
  }
  const remove = (id: string) => {
    queue.current = queue.current.filter((i) => i.id !== id)
    setItems((all) => all.filter((i) => i.id !== id))
  }
  const uploading = items.some((i) => i.state === 'queued' || i.state === 'uploading')

  const policyFor = confirmed.find((p) => p.id === (created?.policy_version_id ?? ''))

  const startAnalysis = async () => {
    if (!created) return
    runKey.current ??= newKey('run')
    try {
      await startRun.mutateAsync(runKey.current)
      toast.success('Analysis started.')
      void navigate(`/cases/${created.id}`)
    } catch (e) {
      toast.error(isApiError(e) ? e.message : 'The analysis could not be started.')
    }
  }

  const outOfScope = !!created && created.scope_status !== 'supported'

  return (
    <div className="mx-auto max-w-4xl">
      <PageHeader
        title="New case"
        description="Create a synthetic knee-MRI case, upload its documents and start the documentation check."
      />
      <Stepper steps={STEPS} current={step} maxReachable={maxStep} onSelect={goTo} />

      {step === 0 && (
        <form
          noValidate
          onSubmit={(e) => {
            e.preventDefault()
            void submitDetails()
          }}
        >
          <DetailsStep
            values={effective}
            errors={errors}
            formErrors={formErrors}
            onChange={patch}
            policies={{
              data: policies.data,
              isLoading: policies.isLoading,
              error: policies.error,
              refetch: () => void policies.refetch(),
            }}
            locked={!!created}
          />
          <div className="mt-4 flex items-center justify-between gap-2">
            <Button asChild variant="ghost">
              <Link to="/cases">Cancel</Link>
            </Button>
            <Button type="submit" disabled={createCase.isPending}>
              {createCase.isPending && <Loader2 className="animate-spin" />}
              {created ? 'Continue' : 'Create case and continue'}
              {!createCase.isPending && <ArrowRight />}
            </Button>
          </div>
        </form>
      )}

      {step === 1 && created && (
        <>
          <DocumentsStep
            items={items}
            documents={documents.data}
            onAddFiles={addFiles}
            onRetry={retry}
            onRemove={remove}
          />
          <div className="mt-4 flex items-center justify-between gap-2">
            <Button variant="outline" onClick={() => goTo(0)}>
              <ArrowLeft /> Back
            </Button>
            <Button onClick={() => goTo(2)} disabled={uploading}>
              {items.length === 0 ? 'Skip for now' : 'Continue to review'} <ArrowRight />
            </Button>
          </div>
        </>
      )}

      {step === 2 && created && (
        <>
          <ReviewStep created={created} policy={policyFor ?? undefined} items={items} />
          <div className="mt-4 flex flex-wrap items-center justify-between gap-2">
            <Button variant="outline" onClick={() => goTo(1)}>
              <ArrowLeft /> Back
            </Button>
            <div className="flex flex-wrap items-center gap-2">
              <Button variant="outline" asChild>
                <Link to={`/cases/${created.id}`}>
                  <FolderOpen /> Open workspace
                </Link>
              </Button>
              <Button
                onClick={() => void startAnalysis()}
                disabled={startRun.isPending || outOfScope}
              >
                {startRun.isPending ? <Loader2 className="animate-spin" /> : <Play />}
                Start analysis now
              </Button>
            </div>
          </div>
        </>
      )}
    </div>
  )
}

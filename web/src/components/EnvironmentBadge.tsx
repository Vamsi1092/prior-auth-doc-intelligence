import { FlaskConical, Sparkles } from 'lucide-react'
import { useHealth } from '@/api/hooks'
import { cn } from '@/lib/utils'
import { TONE_CLASSES } from '@/lib/status'
import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip'

/** Prominent execution-mode chip from GET /health: "Demo mode · synthetic data" or "LLM mode". */
export function EnvironmentBadge() {
  const { data } = useHealth()
  if (!data) return null
  const llm = data.execution_mode === 'llm'
  const Icon = llm ? Sparkles : FlaskConical
  const tone = llm ? (data.llm_configured ? 'violet' : 'amber') : 'blue'
  const text = llm ? 'LLM mode' : 'Demo mode · synthetic data'
  const tip = llm
    ? data.llm_configured
      ? 'Facts are extracted by the language model. Python still validates every citation and decides every status.'
      : 'LLM mode is selected but credentials are not configured; runs will fail until an API key is set.'
    : 'Runs use a deterministic offline extractor on built-in synthetic cases. No LLM calls are made.'
  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <span
          className={cn(
            'inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs font-medium',
            TONE_CLASSES[tone],
          )}
        >
          <Icon className="size-3.5" aria-hidden="true" />
          {text}
          {llm && !data.llm_configured && <span className="font-normal">· not configured</span>}
        </span>
      </TooltipTrigger>
      <TooltipContent>{tip}</TooltipContent>
    </Tooltip>
  )
}

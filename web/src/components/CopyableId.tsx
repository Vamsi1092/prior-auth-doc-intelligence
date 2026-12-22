import { useState } from 'react'
import { Check, Copy } from 'lucide-react'
import { cn, shortId } from '@/lib/utils'
import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip'

interface CopyableIdProps {
  value: string | null | undefined
  /** Characters to show; pass 0 to show the full value. Default 8. */
  chars?: number
  label?: string
  className?: string
}

/** Monospace id/hash with a copy-to-clipboard button. Full value is in the tooltip. */
export function CopyableId({ value, chars = 8, label = 'ID', className }: CopyableIdProps) {
  const [copied, setCopied] = useState(false)
  if (!value) return <span className="text-muted-foreground">—</span>

  const copy = async (e: React.MouseEvent) => {
    e.stopPropagation()
    try {
      await navigator.clipboard.writeText(value)
      setCopied(true)
      setTimeout(() => setCopied(false), 1500)
    } catch {
      /* clipboard unavailable (insecure context): ignore */
    }
  }

  return (
    <span className={cn('inline-flex items-center gap-1', className)}>
      <Tooltip>
        <TooltipTrigger asChild>
          <code className="bg-muted text-foreground/90 rounded px-1.5 py-0.5 font-mono text-xs">
            {chars === 0 ? value : shortId(value, chars)}
          </code>
        </TooltipTrigger>
        <TooltipContent className="font-mono">{value}</TooltipContent>
      </Tooltip>
      <button
        type="button"
        onClick={copy}
        aria-label={copied ? `${label} copied` : `Copy ${label}`}
        className="text-muted-foreground hover:text-foreground hover:bg-accent inline-flex size-6 items-center justify-center rounded"
      >
        {copied ? <Check className="size-3.5 text-tone-green-fg" /> : <Copy className="size-3.5" />}
      </button>
      <span role="status" aria-live="polite" className="sr-only">
        {copied ? `${label} copied to clipboard` : ''}
      </span>
    </span>
  )
}

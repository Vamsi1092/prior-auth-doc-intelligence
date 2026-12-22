import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { cn } from '@/lib/utils'

export interface FilterOption {
  value: string
  label: string
}

interface FilterSelectProps {
  /** Accessible name AND the "All …" label, e.g. "Run status". */
  label: string
  /** Current value; `''` means "all". */
  value: string
  onChange: (value: string) => void
  options: FilterOption[]
  className?: string
}

const ALL = '__all__'

/** Compact toolbar dropdown for DataTable filters. `''` = no filter. */
export function FilterSelect({ label, value, onChange, options, className }: FilterSelectProps) {
  return (
    <Select value={value || ALL} onValueChange={(v) => onChange(v === ALL ? '' : v)}>
      <SelectTrigger
        className={cn(
          'h-8 w-auto min-w-36 text-[13px]',
          value && 'border-primary/50 bg-accent/40',
          className,
        )}
        aria-label={label}
      >
        <SelectValue />
      </SelectTrigger>
      <SelectContent>
        <SelectItem value={ALL}>All {label.toLowerCase()}</SelectItem>
        {options.map((o) => (
          <SelectItem key={o.value} value={o.value}>
            {o.label}
          </SelectItem>
        ))}
      </SelectContent>
    </Select>
  )
}

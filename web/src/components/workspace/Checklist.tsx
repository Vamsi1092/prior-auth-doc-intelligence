import { useCallback, useEffect, useMemo, useRef } from 'react'
import { ChevronDown, ChevronRight, Flag, ListFilter, Paperclip } from 'lucide-react'
import { StatusBadge, EmptyState, Kbd } from '@/components'
import { Card } from '@/components/ui/card'
import { statusMeta } from '@/lib/status'
import { cn } from '@/lib/utils'
import {
  FINDING_STATUS_ORDER,
  type ChecklistFilter,
  type ChecklistItem,
  type ChecklistRow,
  type StatusCounts,
} from './model'

interface ChecklistProps {
  rows: ChecklistRow[]
  selectedKey: string | undefined
  onSelect: (key: string) => void
  onActivate: () => void
  onToggleSection: (item: ChecklistItem) => void
  filter: ChecklistFilter
  onFilter: (f: ChecklistFilter) => void
  counts: StatusCounts
  totalLeaves: number
  openCount: number
  className?: string
}

const INDENT = ['pl-3', 'pl-6', 'pl-9', 'pl-12'] as const

function isTypingTarget(t: EventTarget | null) {
  const el = t as HTMLElement | null
  if (!el) return false
  return (
    el.isContentEditable ||
    ['INPUT', 'TEXTAREA', 'SELECT'].includes(el.tagName) ||
    el.getAttribute?.('role') === 'combobox'
  )
}

function FilterChip({
  active,
  onClick,
  children,
  count,
}: {
  active: boolean
  onClick: () => void
  children: React.ReactNode
  count: number
}) {
  return (
    <button
      type="button"
      aria-pressed={active}
      onClick={onClick}
      className={cn(
        'inline-flex h-7 items-center gap-1.5 rounded-full border px-2.5 text-xs font-medium whitespace-nowrap transition-colors',
        active
          ? 'bg-primary text-primary-foreground border-primary'
          : 'bg-card text-foreground/80 hover:bg-accent',
      )}
    >
      {children}
      <span className={cn('tabular', active ? 'opacity-90' : 'text-muted-foreground')}>
        {count}
      </span>
    </button>
  )
}

/**
 * The requirement checklist in policy order. Leaves are selectable rows (roving tabindex);
 * groups and gates are compact collapsible section headers.
 * Keyboard: j/k or Up/Down move the selection, Enter moves focus to the detail pane.
 */
export function Checklist({
  rows,
  selectedKey,
  onSelect,
  onActivate,
  onToggleSection,
  filter,
  onFilter,
  counts,
  totalLeaves,
  openCount,
  className,
}: ChecklistProps) {
  const leafRows = useMemo(
    () => rows.filter((r): r is Extract<ChecklistRow, { type: 'leaf' }> => r.type === 'leaf'),
    [rows],
  )
  const refs = useRef(new Map<string, HTMLButtonElement>())
  const containerRef = useRef<HTMLDivElement>(null)

  const move = useCallback(
    (delta: number) => {
      if (leafRows.length === 0) return
      const idx = leafRows.findIndex((r) => r.item.key === selectedKey)
      const next =
        leafRows[Math.min(leafRows.length - 1, Math.max(0, (idx === -1 ? 0 : idx) + delta))]
      if (!next) return
      const key = next.item.key
      onSelect(key)
      requestAnimationFrame(() => refs.current.get(key)?.focus())
    },
    [leafRows, selectedKey, onSelect],
  )

  // j / k work anywhere on the page unless the user is typing or a dialog/sheet is open.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.metaKey || e.ctrlKey || e.altKey) return
      if (isTypingTarget(e.target) || document.querySelector('[role="dialog"]')) return
      if (e.key === 'j') move(1)
      else if (e.key === 'k') move(-1)
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [move])

  const onListKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === 'ArrowDown') {
      e.preventDefault()
      move(1)
    } else if (e.key === 'ArrowUp') {
      e.preventDefault()
      move(-1)
    } else if (e.key === 'Home') {
      e.preventDefault()
      move(-leafRows.length)
    } else if (e.key === 'End') {
      e.preventDefault()
      move(leafRows.length)
    } else if (e.key === 'Enter' && (e.target as HTMLElement).dataset.reqKey) {
      e.preventDefault()
      onActivate()
    }
  }

  const tabbableKey = leafRows.some((r) => r.item.key === selectedKey)
    ? selectedKey
    : leafRows[0]?.item.key

  const presentStatuses = FINDING_STATUS_ORDER.filter((s) => counts[s] > 0)

  return (
    <Card className={cn('flex min-h-0 flex-col overflow-hidden', className)}>
      <div className="space-y-2.5 border-b px-3 py-3">
        <div className="flex items-center justify-between gap-2">
          <h2 className="flex items-center gap-1.5 text-sm font-semibold">
            <ListFilter className="text-muted-foreground size-3.5" aria-hidden="true" />
            Requirements
          </h2>
          <p className="text-muted-foreground hidden items-center gap-1 text-[11px] xl:flex">
            <Kbd>j</Kbd>
            <Kbd>k</Kbd> move <Kbd>Enter</Kbd> open
          </p>
        </div>
        <div role="group" aria-label="Filter requirements" className="flex flex-wrap gap-1.5">
          <FilterChip active={filter === 'all'} onClick={() => onFilter('all')} count={totalLeaves}>
            All
          </FilterChip>
          <FilterChip active={filter === 'open'} onClick={() => onFilter('open')} count={openCount}>
            Open items
          </FilterChip>
          {presentStatuses.map((s) => (
            <FilterChip
              key={s}
              active={filter === s}
              onClick={() => onFilter(filter === s ? 'all' : s)}
              count={counts[s]}
            >
              {statusMeta('finding', s).label}
            </FilterChip>
          ))}
        </div>
      </div>

      <div
        ref={containerRef}
        onKeyDown={onListKeyDown}
        className="min-h-0 flex-1 overflow-y-auto overscroll-contain"
      >
        {rows.length === 0 ? (
          <EmptyState
            className="py-10"
            title="No requirements match this filter"
            description="Choose “All” to see the full checklist."
          />
        ) : (
          <ul aria-label="Requirement checklist" className="pb-2">
            {rows.map((row) => {
              if (row.type === 'section') {
                const it = row.item
                return (
                  <li key={`s-${it.key}`} className="mt-1 first:mt-0">
                    <button
                      type="button"
                      aria-expanded={!row.collapsed}
                      onClick={() => onToggleSection(it)}
                      className={cn(
                        'bg-muted/50 hover:bg-muted flex w-full items-center gap-2 border-y py-1.5 pr-3 text-left text-xs',
                        INDENT[Math.min(row.depth, 3)],
                      )}
                    >
                      {row.collapsed ? (
                        <ChevronRight
                          className="text-muted-foreground size-3.5 shrink-0"
                          aria-hidden="true"
                        />
                      ) : (
                        <ChevronDown
                          className="text-muted-foreground size-3.5 shrink-0"
                          aria-hidden="true"
                        />
                      )}
                      <span className="text-muted-foreground font-mono font-medium">{it.key}</span>
                      <span className="min-w-0 flex-1 truncate font-medium" title={it.title}>
                        {it.title}
                      </span>
                      <StatusBadge kind="finding" value={it.status} compact tooltip={false} />
                    </button>
                  </li>
                )
              }
              const it = row.item
              const selected = it.key === selectedKey
              const changed = it.status !== it.originalStatus
              const marker = it.marker !== 'not_reviewed' ? it.marker : null
              return (
                <li key={it.key}>
                  <button
                    ref={(el) => {
                      if (el) refs.current.set(it.key, el)
                      else refs.current.delete(it.key)
                    }}
                    type="button"
                    data-req-key={it.key}
                    aria-current={selected ? 'true' : undefined}
                    tabIndex={it.key === tabbableKey ? 0 : -1}
                    onClick={() => onSelect(it.key)}
                    className={cn(
                      'relative flex w-full items-start gap-3 border-b py-2.5 pr-3 text-left transition-colors',
                      INDENT[Math.min(row.depth, 3)],
                      selected ? 'bg-accent' : 'hover:bg-accent/50',
                    )}
                  >
                    <span
                      aria-hidden="true"
                      className={cn(
                        'absolute inset-y-0 left-0 w-0.5',
                        selected ? 'bg-primary' : 'bg-transparent',
                      )}
                    />
                    <span className="text-muted-foreground w-11 shrink-0 pt-px font-mono text-xs font-medium">
                      {it.key}
                    </span>
                    <span className="min-w-0 flex-1">
                      <span className="line-clamp-2 text-[13px] leading-snug font-medium">
                        {it.title}
                      </span>
                      <span className="text-muted-foreground mt-1 flex flex-wrap items-center gap-x-2.5 gap-y-0.5 text-[11px]">
                        {it.openItem && (
                          <span className="text-tone-amber-fg inline-flex items-center gap-1 font-medium">
                            <Flag className="size-3" aria-hidden="true" /> Open item
                          </span>
                        )}
                        {marker && (
                          <span className="font-medium">{statusMeta('marker', marker).label}</span>
                        )}
                        {changed && (
                          <span>
                            was{' '}
                            <span className="font-medium">
                              {statusMeta('finding', it.originalStatus).label}
                            </span>
                          </span>
                        )}
                        <span className="inline-flex items-center gap-1">
                          <Paperclip className="size-3" aria-hidden="true" />
                          {it.finding.evidence.length}
                          <span className="sr-only"> evidence items</span>
                        </span>
                      </span>
                    </span>
                    <StatusBadge kind="finding" value={it.status} compact tooltip={false} />
                  </button>
                </li>
              )
            })}
          </ul>
        )}
      </div>
    </Card>
  )
}

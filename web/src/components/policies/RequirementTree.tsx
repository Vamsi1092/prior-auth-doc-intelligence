import { useCallback, useMemo, useState } from 'react'
import {
  BookOpen,
  ChevronDown,
  ChevronRight,
  CircleHelp,
  GitFork,
  Layers,
  Route,
} from 'lucide-react'
import type { RequirementNode } from '@/api'
import { StatusBadge } from '@/components/StatusBadge'
import { Button } from '@/components/ui/button'
import { TONE_CLASSES } from '@/lib/status'
import { cn } from '@/lib/utils'
import {
  describeGate,
  describeRule,
  formatLocator,
  GROUP_LABEL,
  gatePathway,
  keyParams,
} from './rules'

interface TreeProps {
  root: RequirementNode
  /** Pathways the version supports (from `scope.supported_pathways`); gates for others are flagged. */
  supportedPathways?: string[]
  /** Node keys changed relative to a comparison version; marked with a "Changed" chip. */
  changedKeys?: ReadonlySet<string>
}

function collectGroupKeys(node: RequirementNode, into: string[] = []): string[] {
  if (node.node_type !== 'predicate' && node.children?.length) into.push(node.key)
  for (const c of node.children ?? []) collectGroupKeys(c, into)
  return into
}

function countLeaves(node: RequirementNode): number {
  if (node.node_type === 'predicate') return 1
  return (node.children ?? []).reduce((n, c) => n + countLeaves(c), 0)
}

/** Collapsible requirement tree with plain-language logic labels and rules. */
export function RequirementTree({ root, supportedPathways, changedKeys }: TreeProps) {
  const [collapsed, setCollapsed] = useState<ReadonlySet<string>>(new Set())
  const groupKeys = useMemo(() => collectGroupKeys(root), [root])

  const toggle = useCallback((key: string) => {
    setCollapsed((prev) => {
      const next = new Set(prev)
      if (next.has(key)) next.delete(key)
      else next.add(key)
      return next
    })
  }, [])

  return (
    <div>
      <div className="mb-3 flex items-center justify-between gap-2">
        <p className="text-muted-foreground text-xs" aria-live="polite">
          {groupKeys.length} groups · {countLeaves(root)} requirements
        </p>
        <div className="flex gap-1">
          <Button variant="ghost" size="xs" onClick={() => setCollapsed(new Set())}>
            Expand all
          </Button>
          <Button
            variant="ghost"
            size="xs"
            onClick={() => setCollapsed(new Set(groupKeys.filter((k) => k !== root.key)))}
          >
            Collapse all
          </Button>
        </div>
      </div>
      <ul aria-label="Requirement tree" className="space-y-2">
        <TreeNode
          node={root}
          depth={0}
          collapsed={collapsed}
          toggle={toggle}
          supportedPathways={supportedPathways}
          changedKeys={changedKeys}
        />
      </ul>
    </div>
  )
}

interface NodeProps extends Omit<TreeProps, 'root'> {
  node: RequirementNode
  depth: number
  collapsed: ReadonlySet<string>
  toggle: (key: string) => void
}

function KeyChip({ children }: { children: React.ReactNode }) {
  return (
    <span className="bg-muted text-foreground/80 rounded border px-1.5 py-0.5 font-mono text-[11px] font-medium">
      {children}
    </span>
  )
}

function ChangedChip() {
  return (
    <span
      className={cn('rounded-md border px-1.5 py-0.5 text-[11px] font-medium', TONE_CLASSES.amber)}
    >
      Changed
    </span>
  )
}

function TreeNode({ node, depth, collapsed, toggle, supportedPathways, changedKeys }: NodeProps) {
  const changed = changedKeys?.has(node.key)
  const locator = formatLocator(node.source_locator as Record<string, unknown>)

  if (node.node_type === 'predicate') {
    const params = keyParams(node.rule_config as Record<string, unknown>)
    return (
      <li>
        <div
          className={cn(
            'bg-card rounded-lg border px-4 py-3 shadow-xs',
            changed && 'border-tone-amber-bd',
          )}
        >
          <div className="flex flex-wrap items-center gap-2">
            <KeyChip>{node.key}</KeyChip>
            <h4 className="text-sm font-medium">{node.description}</h4>
            {changed && <ChangedChip />}
            {params.map((p) => (
              <span
                key={p.label}
                className="text-primary bg-accent rounded-md px-1.5 py-0.5 text-[11px] font-medium tabular"
              >
                {p.label} {p.value}
              </span>
            ))}
          </div>
          <p className="text-muted-foreground mt-1.5 text-[13px] leading-relaxed">
            {describeRule(node.rule_config as Record<string, unknown>)}
          </p>
          {(node.clarification_question || locator) && (
            <dl className="mt-2.5 space-y-1 border-t pt-2.5 text-xs">
              {node.clarification_question && (
                <div className="flex gap-2">
                  <dt className="text-muted-foreground flex shrink-0 items-center gap-1">
                    <CircleHelp className="size-3.5" aria-hidden="true" />
                    <span>Question</span>
                  </dt>
                  <dd className="italic">{node.clarification_question}</dd>
                </div>
              )}
              {locator && (
                <div className="flex gap-2">
                  <dt className="text-muted-foreground flex shrink-0 items-center gap-1">
                    <BookOpen className="size-3.5" aria-hidden="true" />
                    <span>Source</span>
                  </dt>
                  <dd className="font-mono">{locator}</dd>
                </div>
              )}
            </dl>
          )}
        </div>
      </li>
    )
  }

  // Group (all / any) or applicability gate
  const isGate = node.node_type === 'applicability'
  const isOpen = !collapsed.has(node.key)
  const pathway = isGate ? gatePathway(node) : null
  const unsupported =
    pathway !== null && supportedPathways !== undefined && !supportedPathways.includes(pathway)
  const Icon = isGate ? Route : node.node_type === 'any' ? GitFork : Layers
  const logic = isGate
    ? describeGate(node.rule_config as Record<string, unknown>)
    : GROUP_LABEL[node.node_type as 'all' | 'any'].label
  const hint = isGate ? null : GROUP_LABEL[node.node_type as 'all' | 'any'].hint
  const panelId = `node-${node.id}`
  const leafCount = countLeaves(node)

  return (
    <li>
      <div className={cn('bg-muted/40 rounded-lg border', unsupported && 'border-dashed')}>
        <button
          type="button"
          aria-expanded={isOpen}
          aria-controls={panelId}
          onClick={() => toggle(node.key)}
          className="hover:bg-accent/60 flex w-full items-start gap-2.5 rounded-lg px-3 py-2.5 text-left transition-colors"
        >
          {isOpen ? (
            <ChevronDown
              className="text-muted-foreground mt-0.5 size-4 shrink-0"
              aria-hidden="true"
            />
          ) : (
            <ChevronRight
              className="text-muted-foreground mt-0.5 size-4 shrink-0"
              aria-hidden="true"
            />
          )}
          <span className="min-w-0 flex-1">
            <span className="flex flex-wrap items-center gap-2">
              <span
                className={cn(
                  'inline-flex items-center gap-1.5 rounded-md border px-2 py-0.5 text-xs font-semibold',
                  isGate ? TONE_CLASSES.blue : TONE_CLASSES.slate,
                )}
              >
                <Icon className="size-3.5" aria-hidden="true" />
                {logic}
              </span>
              <KeyChip>{node.key}</KeyChip>
              {changed && <ChangedChip />}
              {unsupported && (
                <StatusBadge
                  kind="scope"
                  value="unsupported"
                  label="Not analysed in this version"
                  compact
                />
              )}
            </span>
            <span className="mt-1 block text-sm font-medium">{node.description}</span>
            <span className="text-muted-foreground block text-xs">
              {hint && <>{hint} · </>}
              {leafCount} requirement{leafCount === 1 ? '' : 's'}
              {locator && <> · {locator}</>}
            </span>
          </span>
        </button>
        {isOpen && (
          <ul id={panelId} className="border-border/70 mx-3 mb-3 ml-5 space-y-2 border-l pl-4">
            {(node.children ?? []).map((child) => (
              <TreeNode
                key={child.id}
                node={child}
                depth={depth + 1}
                collapsed={collapsed}
                toggle={toggle}
                supportedPathways={supportedPathways}
                changedKeys={changedKeys}
              />
            ))}
          </ul>
        )}
      </div>
    </li>
  )
}

import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { StatusBadge } from '@/components/StatusBadge'
import { TooltipProvider } from '@/components/ui/tooltip'
import { STATUS_KINDS, STATUS_META, statusMeta } from '@/lib/status'

const wrap = (ui: React.ReactElement) => render(<TooltipProvider>{ui}</TooltipProvider>)

describe('StatusBadge', () => {
  it('always renders text, never colour alone', () => {
    wrap(<StatusBadge kind="finding" value="conflicting" />)
    expect(screen.getByText('Conflicting')).toBeInTheDocument()
  })

  it('renders an icon (hidden from assistive tech) next to the text', () => {
    const { container } = wrap(<StatusBadge kind="finding" value="supported" />)
    const svg = container.querySelector('svg')
    expect(svg).toHaveAttribute('aria-hidden', 'true')
  })

  it('degrades gracefully for unknown values', () => {
    wrap(<StatusBadge kind="run" value="brand_new_state" />)
    expect(screen.getByText('Brand new state')).toBeInTheDocument()
  })

  it('allows a label override', () => {
    wrap(<StatusBadge kind="run" value="queued" label="Waiting" />)
    expect(screen.getByText('Waiting')).toBeInTheDocument()
  })

  it('every status in every kind has a label, icon and tone', () => {
    for (const kind of STATUS_KINDS) {
      for (const value of Object.keys(STATUS_META[kind])) {
        const m = statusMeta(kind, value)
        expect(m.label).toBeTruthy()
        expect(m.icon).toBeTruthy()
        expect(m.tone).toBeTruthy()
      }
    }
  })

  it('covers all six finding statuses from the PRD', () => {
    expect(Object.keys(STATUS_META.finding).sort()).toEqual(
      [
        'conflicting',
        'insufficient',
        'needs_review',
        'not_applicable',
        'not_found',
        'supported',
      ].sort(),
    )
  })
})

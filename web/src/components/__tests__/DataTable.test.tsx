import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import type { ColumnDef } from '@tanstack/react-table'
import { describe, expect, it, vi } from 'vitest'
import { DataTable } from '@/components/DataTable'
import { EmptyState } from '@/components/EmptyState'
import { ApiError } from '@/api/errors'

interface Row {
  id: string
  name: string
  n: number
}
const columns: ColumnDef<Row>[] = [
  { id: 'name', accessorKey: 'name', header: 'Name' },
  { id: 'n', accessorKey: 'n', header: 'Count' },
]
const data: Row[] = [
  { id: 'a', name: 'Charlie', n: 3 },
  { id: 'b', name: 'Alpha', n: 1 },
  { id: 'c', name: 'Bravo', n: 2 },
]
const names = () =>
  screen
    .getAllByRole('row')
    .slice(1)
    .map((r) => within(r).getAllByRole('cell')[0]!.textContent)

describe('DataTable', () => {
  it('renders rows and an accessible caption', () => {
    render(<DataTable caption="Things" columns={columns} data={data} />)
    expect(screen.getByRole('table', { name: 'Things' })).toBeInTheDocument()
    expect(names()).toEqual(['Charlie', 'Alpha', 'Bravo'])
  })

  it('sorts when a header is clicked and exposes aria-sort', async () => {
    render(<DataTable caption="Things" columns={columns} data={data} />)
    await userEvent.click(screen.getByRole('button', { name: /name/i }))
    expect(names()).toEqual(['Alpha', 'Bravo', 'Charlie'])
    expect(screen.getByRole('columnheader', { name: /name/i })).toHaveAttribute(
      'aria-sort',
      'ascending',
    )
    await userEvent.click(screen.getByRole('button', { name: /name/i }))
    expect(names()).toEqual(['Charlie', 'Bravo', 'Alpha'])
  })

  it('filters with the global search and shows a no-results state', async () => {
    render(
      <DataTable
        caption="Things"
        columns={columns}
        data={data}
        searchPlaceholder="Search things…"
      />,
    )
    const box = screen.getByRole('searchbox', { name: 'Search things…' })
    await userEvent.type(box, 'bra')
    expect(names()).toEqual(['Bravo'])
    await userEvent.clear(box)
    await userEvent.type(box, 'zzz')
    expect(screen.getByText('No results')).toBeInTheDocument()
  })

  it('paginates', async () => {
    const many = Array.from({ length: 25 }, (_, i) => ({ id: String(i), name: `Row ${i}`, n: i }))
    render(<DataTable caption="Many" columns={columns} data={many} pageSize={10} />)
    expect(names()).toHaveLength(10)
    expect(screen.getByText(/Showing 1–10 of 25/)).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Next page' }))
    expect(screen.getByText(/Showing 11–20 of 25/)).toBeInTheDocument()
  })

  it('shows the empty node, loading skeleton and error state', () => {
    const { rerender } = render(
      <DataTable
        caption="E"
        columns={columns}
        data={[]}
        empty={<EmptyState title="Nothing here" />}
      />,
    )
    expect(screen.getByText('Nothing here')).toBeInTheDocument()

    rerender(<DataTable caption="E" columns={columns} data={undefined} isLoading />)
    expect(screen.getByRole('status', { name: 'Loading' })).toBeInTheDocument()

    const retry = vi.fn()
    rerender(
      <DataTable
        caption="E"
        columns={columns}
        data={undefined}
        error={new ApiError(500, 'internal_error', 'Boom')}
        onRetry={retry}
      />,
    )
    expect(screen.getByRole('alert')).toHaveTextContent('Boom')
    expect(screen.getByRole('alert')).toHaveTextContent('internal_error')
  })

  it('activates a row with Enter when onRowClick is set', async () => {
    const onRowClick = vi.fn()
    render(<DataTable caption="Things" columns={columns} data={data} onRowClick={onRowClick} />)
    const row = screen.getAllByRole('row')[1]!
    row.focus()
    await userEvent.keyboard('{Enter}')
    expect(onRowClick).toHaveBeenCalledWith(data[0])
  })
})

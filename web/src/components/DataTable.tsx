import { useEffect, useRef, useState } from 'react'
import {
  flexRender,
  getCoreRowModel,
  getFilteredRowModel,
  getPaginationRowModel,
  getSortedRowModel,
  useReactTable,
  type ColumnDef,
  type SortingState,
  type VisibilityState,
} from '@tanstack/react-table'
import {
  ArrowDown,
  ArrowUp,
  ChevronLeft,
  ChevronRight,
  ChevronsUpDown,
  Columns3,
  Search,
  SearchX,
} from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import {
  DropdownMenu,
  DropdownMenuCheckboxItem,
  DropdownMenuContent,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table'
import { EmptyState } from './EmptyState'
import { ErrorState } from './ErrorState'
import { Kbd } from './Kbd'
import { TableSkeleton } from './Skeletons'
import { cn } from '@/lib/utils'

declare module '@tanstack/react-table' {
  // eslint-disable-next-line @typescript-eslint/no-unused-vars
  interface ColumnMeta<TData, TValue> {
    /** Classes for both header and cells (width, alignment, `hidden lg:table-cell`). */
    className?: string
    /** Human label in the "Columns" menu (defaults to the column id). */
    label?: string
  }
}

export interface DataTableProps<T> {
  /** Accessible name of the table (required: screen readers announce it). */
  caption: string
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  columns: ColumnDef<T, any>[]
  data: T[] | undefined
  isLoading?: boolean
  error?: unknown
  onRetry?: () => void
  /** Shows a global search box when set. Searches every column's accessor value. */
  searchPlaceholder?: string
  /** Filter controls (selects etc.) rendered next to the search box. */
  toolbar?: React.ReactNode
  /** Rendered when there is no data at all (not when filters hide every row). */
  empty?: React.ReactNode
  /** Makes rows clickable/keyboard-activatable (Enter). Also add a real link in a cell. */
  onRowClick?: (row: T) => void
  getRowId?: (row: T) => string
  pageSize?: number
  initialSorting?: SortingState
  initialColumnVisibility?: VisibilityState
  hideColumnToggle?: boolean
  className?: string
}

/**
 * Enterprise table on TanStack Table v8: sortable headers, global search (press `/` to focus),
 * column visibility, pagination, loading skeleton, empty / filtered-empty / error states.
 * Client-side: pass the full (<=100 row) result. For server-side paging use `useCases({offset})`
 * and render your own pager.
 */
export function DataTable<T>({
  caption,
  columns,
  data,
  isLoading,
  error,
  onRetry,
  searchPlaceholder,
  toolbar,
  empty,
  onRowClick,
  getRowId,
  pageSize = 10,
  initialSorting = [],
  initialColumnVisibility = {},
  hideColumnToggle,
  className,
}: DataTableProps<T>) {
  const [sorting, setSorting] = useState<SortingState>(initialSorting)
  const [globalFilter, setGlobalFilter] = useState('')
  const [columnVisibility, setColumnVisibility] = useState<VisibilityState>(initialColumnVisibility)
  const searchRef = useRef<HTMLInputElement>(null)

  const table = useReactTable<T>({
    data: data ?? [],
    columns,
    state: { sorting, globalFilter, columnVisibility },
    onSortingChange: setSorting,
    onGlobalFilterChange: setGlobalFilter,
    onColumnVisibilityChange: setColumnVisibility,
    globalFilterFn: 'includesString',
    getRowId,
    getCoreRowModel: getCoreRowModel(),
    getSortedRowModel: getSortedRowModel(),
    getFilteredRowModel: getFilteredRowModel(),
    getPaginationRowModel: getPaginationRowModel(),
    initialState: { pagination: { pageSize } },
  })

  // "/" focuses the search box (unless the user is typing somewhere).
  useEffect(() => {
    if (!searchPlaceholder) return
    const onKey = (e: KeyboardEvent) => {
      const el = e.target as HTMLElement | null
      const typing =
        el && (el.tagName === 'INPUT' || el.tagName === 'TEXTAREA' || el.isContentEditable)
      if (e.key === '/' && !typing && !e.metaKey && !e.ctrlKey) {
        e.preventDefault()
        searchRef.current?.focus()
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [searchPlaceholder])

  const total = data?.length ?? 0
  const filtered = table.getFilteredRowModel().rows.length
  const rows = table.getRowModel().rows
  const { pageIndex, pageSize: ps } = table.getState().pagination
  const from = filtered === 0 ? 0 : pageIndex * ps + 1
  const to = Math.min(filtered, (pageIndex + 1) * ps)
  const colCount = table.getVisibleLeafColumns().length

  const showToolbar = !!searchPlaceholder || !!toolbar || !hideColumnToggle

  return (
    <div className={cn('bg-card overflow-hidden rounded-xl border shadow-xs', className)}>
      {showToolbar && (
        <div className="flex flex-wrap items-center gap-2 border-b px-3 py-2.5">
          {searchPlaceholder && (
            <div className="relative w-full max-w-72 min-w-48">
              <Search
                className="text-muted-foreground pointer-events-none absolute top-1/2 left-2.5 size-4 -translate-y-1/2"
                aria-hidden="true"
              />
              <Input
                ref={searchRef}
                type="search"
                value={globalFilter}
                onChange={(e) => setGlobalFilter(e.target.value)}
                placeholder={searchPlaceholder}
                aria-label={searchPlaceholder}
                className="h-8 pr-8 pl-8"
              />
              <Kbd className="absolute top-1/2 right-2 -translate-y-1/2">/</Kbd>
            </div>
          )}
          {toolbar}
          <div className="ml-auto flex items-center gap-2">
            {!hideColumnToggle && (
              <DropdownMenu>
                <DropdownMenuTrigger asChild>
                  <Button variant="outline" size="sm">
                    <Columns3 /> Columns
                  </Button>
                </DropdownMenuTrigger>
                <DropdownMenuContent align="end">
                  <DropdownMenuLabel>Toggle columns</DropdownMenuLabel>
                  <DropdownMenuSeparator />
                  {table
                    .getAllLeafColumns()
                    .filter((c) => c.getCanHide())
                    .map((c) => (
                      <DropdownMenuCheckboxItem
                        key={c.id}
                        checked={c.getIsVisible()}
                        onCheckedChange={(v) => c.toggleVisibility(!!v)}
                        onSelect={(e) => e.preventDefault()}
                      >
                        {c.columnDef.meta?.label ?? c.id}
                      </DropdownMenuCheckboxItem>
                    ))}
                </DropdownMenuContent>
              </DropdownMenu>
            )}
          </div>
        </div>
      )}

      {error ? (
        <ErrorState error={error} title="Could not load data" onRetry={onRetry} />
      ) : isLoading ? (
        <TableSkeleton cols={Math.min(colCount, 7)} />
      ) : total === 0 ? (
        (empty ?? <EmptyState title="No data" />)
      ) : (
        <Table aria-label={caption}>
          <TableHeader>
            {table.getHeaderGroups().map((hg) => (
              <TableRow key={hg.id} className="hover:bg-transparent">
                {hg.headers.map((header) => {
                  const sorted = header.column.getIsSorted()
                  const canSort = header.column.getCanSort()
                  return (
                    <TableHead
                      key={header.id}
                      scope="col"
                      aria-sort={
                        sorted === 'asc'
                          ? 'ascending'
                          : sorted === 'desc'
                            ? 'descending'
                            : undefined
                      }
                      className={header.column.columnDef.meta?.className}
                    >
                      {header.isPlaceholder ? null : canSort ? (
                        <button
                          type="button"
                          onClick={header.column.getToggleSortingHandler()}
                          className="hover:text-foreground -ml-1.5 inline-flex items-center gap-1 rounded px-1.5 py-1"
                        >
                          {flexRender(header.column.columnDef.header, header.getContext())}
                          {sorted === 'asc' ? (
                            <ArrowUp className="size-3.5" aria-hidden="true" />
                          ) : sorted === 'desc' ? (
                            <ArrowDown className="size-3.5" aria-hidden="true" />
                          ) : (
                            <ChevronsUpDown className="size-3.5 opacity-50" aria-hidden="true" />
                          )}
                        </button>
                      ) : (
                        flexRender(header.column.columnDef.header, header.getContext())
                      )}
                    </TableHead>
                  )
                })}
              </TableRow>
            ))}
          </TableHeader>
          <TableBody>
            {rows.length === 0 ? (
              <TableRow className="hover:bg-transparent">
                <TableCell colSpan={colCount}>
                  <EmptyState
                    icon={SearchX}
                    title="No results"
                    description="No rows match your search or filters."
                    action={
                      globalFilter ? (
                        <Button variant="outline" size="sm" onClick={() => setGlobalFilter('')}>
                          Clear search
                        </Button>
                      ) : undefined
                    }
                  />
                </TableCell>
              </TableRow>
            ) : (
              rows.map((row) => (
                <TableRow
                  key={row.id}
                  className={cn(onRowClick && 'cursor-pointer')}
                  tabIndex={onRowClick ? 0 : undefined}
                  onClick={onRowClick ? () => onRowClick(row.original) : undefined}
                  onKeyDown={
                    onRowClick
                      ? (e) => {
                          if (
                            e.target === e.currentTarget &&
                            (e.key === 'Enter' || e.key === ' ')
                          ) {
                            e.preventDefault()
                            onRowClick(row.original)
                          }
                        }
                      : undefined
                  }
                >
                  {row.getVisibleCells().map((cell) => (
                    <TableCell key={cell.id} className={cell.column.columnDef.meta?.className}>
                      {flexRender(cell.column.columnDef.cell, cell.getContext())}
                    </TableCell>
                  ))}
                </TableRow>
              ))
            )}
          </TableBody>
        </Table>
      )}

      {!error && !isLoading && total > 0 && (
        <div className="text-muted-foreground flex flex-wrap items-center justify-between gap-3 border-t px-3 py-2 text-xs">
          <span className="tabular" aria-live="polite">
            {filtered === 0
              ? '0 results'
              : `Showing ${from}–${to} of ${filtered}${filtered !== total ? ` (filtered from ${total})` : ''}`}
          </span>
          <div className="flex items-center gap-3">
            <label className="flex items-center gap-2">
              Rows
              <Select value={String(ps)} onValueChange={(v) => table.setPageSize(Number(v))}>
                <SelectTrigger className="h-7 w-16 text-xs" aria-label="Rows per page">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {[10, 25, 50, 100].map((n) => (
                    <SelectItem key={n} value={String(n)}>
                      {n}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </label>
            <div className="flex items-center gap-1">
              <Button
                variant="outline"
                size="icon-sm"
                onClick={() => table.previousPage()}
                disabled={!table.getCanPreviousPage()}
                aria-label="Previous page"
              >
                <ChevronLeft />
              </Button>
              <span className="tabular min-w-16 text-center">
                {table.getPageCount() === 0 ? 0 : pageIndex + 1} / {table.getPageCount()}
              </span>
              <Button
                variant="outline"
                size="icon-sm"
                onClick={() => table.nextPage()}
                disabled={!table.getCanNextPage()}
                aria-label="Next page"
              >
                <ChevronRight />
              </Button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}

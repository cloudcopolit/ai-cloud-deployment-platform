'use client'

import { useState } from 'react'
import { ArrowDown, ArrowUp, ChevronsUpDown } from 'lucide-react'

import { useMovedRows } from '@/components/motion/use-moved-rows'
import { cn } from '@/lib/utils'

export type Column<Row> = {
  id: string
  header: string
  cell: (row: Row) => React.ReactNode
  /** makes the column sortable */
  by?: (row: Row) => string | number
  align?: 'end'
  /** on a phone: the first line of the entry, without its label */
  lead?: boolean
  className?: string
}

/* The table looks at its own width, not at the window's: beside a panel it is narrow on a large
   screen too. Tailwind needs the whole class names, so both widths are written out. */
const STACKED = {
  normal: {
    table: '@max-xl:block',
    head: '@max-xl:sr-only',
    row: '@max-xl:grid @max-xl:grid-cols-[minmax(0,1fr)] @max-xl:gap-1.5 @max-xl:p-3.5',
    cell: '@max-xl:p-0 @max-xl:text-start @max-xl:wrap-anywhere',
    label:
      '@max-xl:grid @max-xl:grid-cols-[7rem_minmax(0,1fr)] @max-xl:before:text-xs @max-xl:before:leading-5 @max-xl:before:text-muted-foreground @max-xl:before:content-[attr(data-label)]'
  },
  wide: {
    table: '@max-4xl:block',
    head: '@max-4xl:sr-only',
    row: '@max-4xl:grid @max-4xl:grid-cols-[minmax(0,1fr)] @max-4xl:gap-1.5 @max-4xl:p-3.5',
    cell: '@max-4xl:p-0 @max-4xl:text-start @max-4xl:wrap-anywhere',
    label:
      '@max-4xl:grid @max-4xl:grid-cols-[7rem_minmax(0,1fr)] @max-4xl:before:text-xs @max-4xl:before:leading-5 @max-4xl:before:text-muted-foreground @max-4xl:before:content-[attr(data-label)]'
  }
}

/**
 * One table for the product. Where it has no room, each row becomes a block with labels, from the same
 * elements; the roles are written out because `display` would otherwise take them away.
 */
export function DataTable<Row>({
  caption,
  columns,
  rows,
  rowKey,
  empty,
  sort: first,
  wide = false,
  moves = false
}: {
  caption: string
  columns: Column<Row>[]
  rows: Row[]
  rowKey: (row: Row) => string
  empty: React.ReactNode
  sort?: { id: string; down?: boolean }
  /** six columns or more: becomes blocks earlier */
  wide?: boolean
  /** rows glide to their new place when the order changes. Never where somebody decides */
  moves?: boolean
}) {
  const [sort, setSort] = useState(first)
  const stacked = STACKED[wide ? 'wide' : 'normal']
  const by = columns.find((column) => column.id === sort?.id)?.by
  const shown = by
    ? [...rows].sort((a, b) => {
        const [x, y] = [by(a), by(b)]
        return (x < y ? -1 : x > y ? 1 : 0) * (sort?.down ? -1 : 1)
      })
    : rows
  const body = useMovedRows<HTMLTableSectionElement>(moves ? shown.map(rowKey).join() : '')
  if (!rows.length) return <>{empty}</>
  return (
    <div className="@container overflow-x-auto rounded-xl border">
      <table role="table" className={cn('w-full text-start text-sm', stacked.table)}>
        <caption className="sr-only">{caption}</caption>
        <thead role="rowgroup" className={cn('bg-muted text-xs text-muted-foreground', stacked.head)}>
          <tr role="row">
            {columns.map((column) => {
              const active = sort?.id === column.id
              const Arrow = !active ? ChevronsUpDown : sort.down ? ArrowDown : ArrowUp
              return (
                <th
                  key={column.id}
                  role="columnheader"
                  scope="col"
                  aria-sort={column.by ? (active ? (sort.down ? 'descending' : 'ascending') : 'none') : undefined}
                  className={cn('h-9 px-3.5 text-start font-medium whitespace-nowrap', column.align === 'end' && 'text-end')}
                >
                  {column.by ? (
                    <button
                      type="button"
                      onClick={() => setSort({ id: column.id, down: active && !sort.down })}
                      className="inline-flex min-h-6 items-center gap-1 rounded-sm hover:text-foreground"
                    >
                      {column.header}
                      <Arrow className="size-3.5" aria-hidden />
                    </button>
                  ) : (
                    column.header
                  )}
                </th>
              )
            })}
          </tr>
        </thead>
        <tbody ref={body} role="rowgroup" className={cn('divide-y', stacked.table)}>
          {shown.map((row) => (
            <tr key={rowKey(row)} data-row={rowKey(row)} role="row" className={cn('hover:bg-muted/50', stacked.row)}>
              {columns.map((column) => (
                <td
                  key={column.id}
                  role="cell"
                  data-label={column.header}
                  className={cn(
                    'px-3.5 py-2.5 align-top',
                    column.align === 'end' && 'text-end',
                    stacked.cell,
                    !column.lead && stacked.label,
                    column.className
                  )}
                >
                  <div className="min-w-0">{column.cell(row)}</div>
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

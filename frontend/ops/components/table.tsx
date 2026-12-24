import { cn } from '@/lib/utils'

export { Section } from './section'

/**
 * Rows of facts, drawn on the server. It scrolls sideways by itself, so a page never does. The
 * console is made for a desk; customers have a table that becomes blocks on a phone (DataTable).
 */
export function Table({
  label,
  head,
  children,
  empty
}: {
  label: string
  /** a name that starts with "#" is a column of numbers */
  head: string[]
  children: React.ReactNode[]
  empty: string
}) {
  if (children.length === 0) {
    return <p className="rounded-xl border border-dashed p-6 text-center text-sm text-muted-foreground">{empty}</p>
  }
  return (
    <div tabIndex={0} role="group" aria-label={label} className="relative overflow-x-auto rounded-xl border">
      <table className="w-full text-start text-sm">
        <thead className="bg-muted text-xs text-muted-foreground">
          <tr>
            {head.map((name) => (
              <th
                key={name || 'actions'}
                scope="col"
                className={cn('h-9 px-3.5 text-start font-medium whitespace-nowrap', name.startsWith('#') && 'text-end')}
              >
                {name ? name.replace('#', '') : <span className="sr-only">What you can do</span>}
              </th>
            ))}
          </tr>
        </thead>
        <tbody className="divide-y">{children}</tbody>
      </table>
    </div>
  )
}

export function Cell({
  children,
  number = false,
  className
}: {
  children: React.ReactNode
  number?: boolean
  className?: string
}) {
  return (
    <td className={cn('px-3.5 py-2.5 align-top', number && 'text-end whitespace-nowrap tabular-nums', className)}>{children}</td>
  )
}

export function Figure({ name, value, note }: { name: string; value: React.ReactNode; note?: React.ReactNode }) {
  return (
    <div className="-me-px -mb-px border-e border-b px-3.5 py-3">
      <dt className="text-xs text-muted-foreground">{name}</dt>
      <dd className="mt-1 text-xl font-semibold tabular-nums">
        {value}
        {note ? <span className="mt-0.5 block text-xs font-normal text-muted-foreground">{note}</span> : null}
      </dd>
    </div>
  )
}

/** Figures in one ruled grid, like the facts of an environment. */
export function Figures({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <dl aria-label={label} className="grid grid-cols-2 overflow-hidden rounded-xl border bg-card lg:grid-cols-4">
      {children}
    </dl>
  )
}

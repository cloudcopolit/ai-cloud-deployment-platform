/** Rows of facts. Scrolls sideways by itself, so a page never does. */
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
    <div tabIndex={0} role="region" aria-label={label} className="overflow-x-auto rounded-xl border bg-card">
      <table className="w-full text-left text-sm">
        <thead className="border-b text-muted-foreground">
          <tr>
            {head.map((name) => (
              <th
                key={name}
                scope="col"
                className={`px-4 py-2.5 font-medium whitespace-nowrap ${name.startsWith('#') ? 'text-right' : ''}`}
              >
                {name.replace('#', '')}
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
  className = ''
}: {
  children: React.ReactNode
  number?: boolean
  className?: string
}) {
  return (
    <td className={`px-4 py-2.5 align-top ${number ? 'text-right tabular-nums whitespace-nowrap' : ''} ${className}`}>
      {children}
    </td>
  )
}

export function Section({
  title,
  children,
  action
}: {
  title: string
  children: React.ReactNode
  action?: React.ReactNode
}) {
  return (
    <section aria-label={title} className="min-w-0 space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="font-display text-lg font-semibold">{title}</h2>
        {action}
      </div>
      {children}
    </section>
  )
}

export function Figure({ name, value, note }: { name: string; value: React.ReactNode; note?: React.ReactNode }) {
  return (
    <div className="rounded-xl border bg-card p-4">
      <p className="text-sm text-muted-foreground">{name}</p>
      <p className="mt-1 font-display text-2xl font-semibold tabular-nums">{value}</p>
      {note ? <p className="mt-1 text-xs text-muted-foreground">{note}</p> : null}
    </div>
  )
}

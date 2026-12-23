import { cn } from '@/lib/utils'

/** A part of a page with a heading of its own. A box only when what is in it belongs together. */
export function Section({
  title,
  number,
  aside,
  children,
  id,
  className
}: {
  title: string
  /** sections of a plan have numbers, so that people can talk about "section 1" */
  number?: number
  aside?: React.ReactNode
  children: React.ReactNode
  id: string
  className?: string
}) {
  return (
    <section aria-labelledby={id} className={cn('space-y-3', className)}>
      <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
        <h2 id={id} className="flex gap-2.5 text-lg font-semibold">
          {number ? <span className="text-muted-foreground tabular-nums">{number}</span> : null}
          {title}
        </h2>
        {aside ? <div className="text-sm text-muted-foreground">{aside}</div> : null}
      </div>
      {children}
    </section>
  )
}

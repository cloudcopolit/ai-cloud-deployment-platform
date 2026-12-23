import { cn } from '@/lib/utils'

/** A titled block of a page. */
export function Panel({
  title,
  description,
  actions,
  className,
  children
}: {
  title: string
  description?: React.ReactNode
  actions?: React.ReactNode
  className?: string
  children?: React.ReactNode
}) {
  const id = title.toLowerCase().replaceAll(/[^a-z0-9]+/g, '-')
  return (
    <section aria-labelledby={id} className={cn('space-y-3 rounded-xl border bg-card p-4 sm:p-5', className)}>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0 space-y-1">
          <h2 id={id} className="text-base font-semibold">
            {title}
          </h2>
          {description ? <p className="max-w-prose text-sm text-muted-foreground">{description}</p> : null}
        </div>
        {actions}
      </div>
      {children}
    </section>
  )
}

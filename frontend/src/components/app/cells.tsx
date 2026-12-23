import { cn } from '@/lib/utils'

/**
 * Facts in a ruled grid, like the title block of a technical drawing. The same block stands on top
 * of a plan, an environment and a release, so the eye finds the same fact in the same place.
 */
export function Cells({ label, children, className }: { label: string; children: React.ReactNode; className?: string }) {
  return (
    <dl
      aria-label={label}
      className={cn('grid grid-cols-2 overflow-hidden rounded-xl border bg-card md:grid-cols-3 wide:grid-cols-6', className)}
    >
      {children}
    </dl>
  )
}

export function Cell({
  label,
  children,
  detail,
  className,
  ...rest
}: {
  label: string
  children: React.ReactNode
  /** a second, quieter line */
  detail?: React.ReactNode
  className?: string
} & Omit<React.ComponentProps<'div'>, 'children'>) {
  return (
    <div className={cn('-me-px -mb-px min-w-0 border-e border-b px-3.5 py-3', className)} {...rest}>
      <dt className="text-xs text-muted-foreground">{label}</dt>
      <dd className="mt-1 text-sm font-medium">
        {children}
        {detail ? <span className="mt-0.5 block text-xs font-normal text-muted-foreground">{detail}</span> : null}
      </dd>
    </div>
  )
}

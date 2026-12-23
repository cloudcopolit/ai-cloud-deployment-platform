import { ChevronRight } from 'lucide-react'

import { cn } from '@/lib/utils'

/** Details on demand, with the browser's own element: it works without script and can be searched. */
export function Disclosure({
  title,
  count,
  open,
  children,
  className
}: {
  title: React.ReactNode
  count?: React.ReactNode
  open?: boolean
  children: React.ReactNode
  className?: string
}) {
  return (
    <details open={open} className={cn('group/disclosure', className)}>
      <summary className="flex min-h-9 cursor-pointer list-none items-center gap-2 rounded-md text-sm font-medium [&::-webkit-details-marker]:hidden">
        <ChevronRight
          className="size-4 shrink-0 text-muted-foreground transition-transform group-open/disclosure:rotate-90 rtl:rotate-180 rtl:group-open/disclosure:rotate-90"
          aria-hidden
        />
        <span>{title}</span>
        {count !== undefined ? <span className="font-normal text-muted-foreground">{count}</span> : null}
      </summary>
      <div className="pt-1 pb-2">{children}</div>
    </details>
  )
}

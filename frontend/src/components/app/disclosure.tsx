import { ChevronRight } from 'lucide-react'

/** Details on demand, with the browser's own element: it works without script and can be searched. */
export function Disclosure({
  title,
  count,
  open,
  onOpen,
  children,
  className
}: {
  title: React.ReactNode
  count?: React.ReactNode
  open?: boolean
  /** for what is asked of the server only when somebody wants to see it */
  onOpen?: () => void
  children: React.ReactNode
  className?: string
}) {
  return (
    <details open={open} onToggle={onOpen && ((event) => event.currentTarget.open && onOpen())} className={className}>
      <summary className="flex min-h-9 cursor-pointer list-none items-center gap-2 rounded-md text-sm font-medium [&::-webkit-details-marker]:hidden">
        <ChevronRight
          className="size-4 shrink-0 text-muted-foreground transition-transform in-[details[open]>summary]:rotate-90 rtl:not-in-[details[open]>summary]:rotate-180"
          aria-hidden
        />
        <span className="shrink-0">{title}</span>
        {count !== undefined ? <span className="min-w-0 font-normal text-muted-foreground">{count}</span> : null}
      </summary>
      <div className="pt-1 pb-2">{children}</div>
    </details>
  )
}

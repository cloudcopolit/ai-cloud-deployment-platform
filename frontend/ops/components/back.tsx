import Link from 'next/link'
import { ArrowLeft } from 'lucide-react'

/** Out of a detail page, to the list it belongs to. */
export function Back({ href, children }: { href: string; children: React.ReactNode }) {
  return (
    <Link
      href={href}
      className="-mb-6 inline-flex min-h-6 items-center gap-1.5 text-sm text-muted-foreground hover:text-foreground hover:underline"
    >
      <ArrowLeft className="size-3.5 rtl:-scale-x-100" aria-hidden />
      {children}
    </Link>
  )
}

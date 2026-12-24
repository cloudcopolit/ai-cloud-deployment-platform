'use client'

import { ChevronLeft, ChevronRight } from 'lucide-react'

import Link, { usePage } from '@/components/app/link'
import { placesOf } from '@/components/app/places'
import type { Project } from '@/lib/api/schemas'
import { cn } from '@/lib/utils'
import { useText } from '#text'

/** Stays on top of a long page, so nobody forgets in which environment they are. */
export function Breadcrumb({ projects }: { projects: Project[] }) {
  const t = useText()
  const places = placesOf(usePage(), projects, t)
  return (
    <nav aria-label={t('Where you are')} className="min-w-0 flex-1">
      <ol className="flex items-center gap-1 text-sm">
        {places.map(({ label, href }, i) => {
          const last = i === places.length - 1
          return (
            // a phone has room for the way up; the name of the page stands right below
            <li
              key={label + i}
              className={cn('flex min-w-0 items-center gap-1', places.length > 1 && i !== places.length - 2 && 'max-md:hidden')}
            >
              {i ? (
                <ChevronRight
                  className={cn(
                    'size-3.5 shrink-0 text-muted-foreground rtl:rotate-180',
                    i === places.length - 2 && 'max-md:hidden'
                  )}
                  aria-hidden
                />
              ) : null}
              {href && !last ? (
                <Link
                  href={href}
                  className="inline-flex min-h-8 min-w-0 items-center text-muted-foreground hover:text-foreground hover:underline"
                >
                  <ChevronLeft className="-ms-1 me-0.5 size-4 shrink-0 md:hidden rtl:rotate-180" aria-hidden />
                  <span className="truncate">{label}</span>
                </Link>
              ) : (
                <span className="truncate font-medium" aria-current="page">
                  {label}
                </span>
              )}
            </li>
          )
        })}
      </ol>
    </nav>
  )
}

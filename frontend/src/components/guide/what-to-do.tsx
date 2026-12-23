import Link from 'next/link'

import { explanationOf } from '@/lib/guide'

/** Next to an error code: the place in the guide that explains it. */
export function WhatToDo({ code }: { code: string | null | undefined }) {
  if (!code) return null
  return (
    <Link
      href={explanationOf(code)}
      target="_blank"
      className="inline-flex min-h-6 items-center text-sm font-medium underline underline-offset-4"
    >
      What this means and what to do
    </Link>
  )
}

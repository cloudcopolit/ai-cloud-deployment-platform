import Link from '@/components/app/link'

import { explanationOf } from '@/lib/guide'
import { useText } from '#text'

/** Next to an error code: the place in the guide that explains it. */
export function WhatToDo({ code }: { code: string | null | undefined }) {
  const t = useText()
  if (!code) return null
  return (
    <Link
      href={explanationOf(code)}
      target="_blank"
      className="inline-flex min-h-6 items-center text-sm font-medium underline underline-offset-4"
    >
      {t('What this means and what to do')}
    </Link>
  )
}

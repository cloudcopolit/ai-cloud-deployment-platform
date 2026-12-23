'use client'

import Link from 'next/link'
import { useSyncExternalStore } from 'react'

import { Notice } from '@/components/app/states'
import { rememberedInvitation } from '@/lib/invitation'

const never = () => () => undefined

/** Signing in ends on the overview; this leads back to the invitation somebody came for. */
export function PendingInvitation() {
  const waiting = useSyncExternalStore(never, () => rememberedInvitation() !== null, () => false)
  if (!waiting) return null
  return (
    <Notice title="You have an invitation to a team">
      <Link href="/invite" className="underline underline-offset-4">
        Open it
      </Link>
    </Notice>
  )
}

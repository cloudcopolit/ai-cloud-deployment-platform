'use client'

import Link from '@/components/app/link'
import { useSyncExternalStore } from 'react'

import { Notice } from '@/components/app/states'
import { rememberedInvitation } from '@/lib/invitation'
import { useText } from '#text'

const never = () => () => undefined

/** Signing in ends on the overview; this leads back to the invitation somebody came for. */
export function PendingInvitation() {
  const t = useText()
  const waiting = useSyncExternalStore(
    never,
    () => rememberedInvitation() !== null,
    () => false
  )
  if (!waiting) return null
  return (
    <Notice title={t('You have an invitation to a team')}>
      <Link href="/invite" className="underline underline-offset-4">
        {t('Open it')}
      </Link>
    </Notice>
  )
}

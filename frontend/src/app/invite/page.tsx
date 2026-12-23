import { Suspense } from 'react'

import { Logo } from '@/components/brand/logo'
import { Skeleton } from '@/components/ui/skeleton'
import { getCurrentUser } from '@/lib/session'
import { InvitationCard } from './_components/invitation-card'

export const metadata = { title: 'Invitation', robots: { index: false, follow: false }, referrer: 'no-referrer' as const }

export default function InvitePage() {
  return (
    <main id="main" className="mx-auto flex min-h-svh w-full max-w-md flex-col justify-center gap-6 p-6">
      <Logo className="h-8" />
      <Suspense fallback={<Skeleton className="h-56 w-full rounded-2xl" />}>
        <Invitation />
      </Suspense>
    </main>
  )
}

async function Invitation() {
  const user = await getCurrentUser()
  return <InvitationCard signedIn={user !== null} />
}

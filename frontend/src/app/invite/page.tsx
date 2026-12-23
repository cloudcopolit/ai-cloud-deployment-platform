import { Suspense } from 'react'

import { ErrorState } from '@/components/app/states'
import { Logo } from '@/components/brand/logo'
import { Skeleton } from '@/components/ui/skeleton'
import { BRAND_FONT } from '@/lib/brand-font'
import { cn } from '@/lib/utils'
import { whoIsThis } from '@/lib/session'
import { InvitationCard } from './_components/invitation-card'

export const metadata = { title: 'Invitation', robots: { index: false, follow: false }, referrer: 'no-referrer' as const }

export default function InvitePage() {
  return (
    <main id="main" className={cn(BRAND_FONT, 'mx-auto flex min-h-svh w-full max-w-md flex-col justify-center gap-6 p-6')}>
      <Logo className="h-8" />
      <Suspense fallback={<Skeleton className="h-56 w-full rounded-xl" />}>
        <Invitation />
      </Suspense>
    </main>
  )
}

async function Invitation() {
  const who = await whoIsThis()
  if (who.state === 'unknown') return <ErrorState failure={who.failure} />
  return <InvitationCard signedIn={who.state === 'in'} />
}

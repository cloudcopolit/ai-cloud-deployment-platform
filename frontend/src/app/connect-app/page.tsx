import { Suspense } from 'react'

import { ErrorState } from '@/components/app/states'
import { Logo } from '@/components/brand/logo'
import { Skeleton } from '@/components/ui/skeleton'
import { BRAND_FONT } from '@/lib/brand-font'
import { whoIsThis } from '@/lib/session'
import { cn } from '@/lib/utils'
import { Consent } from './_components/consent'

export const metadata = { title: 'Connect an app', robots: { index: false, follow: false }, referrer: 'no-referrer' as const }

/** Where an assistant of somebody else sends a person who wants to let it in (ADR-078). */
export default function ConnectAppPage() {
  return (
    <main id="main" className={cn(BRAND_FONT, 'mx-auto flex min-h-svh w-full max-w-lg flex-col justify-center gap-6 p-6')}>
      <Logo className="h-8 self-start" />
      <Suspense fallback={<Skeleton className="h-96 w-full rounded-xl" />}>
        <Who />
      </Suspense>
    </main>
  )
}

async function Who() {
  const who = await whoIsThis()
  if (who.state === 'unknown') return <ErrorState failure={who.failure} />
  return <Consent person={who.state === 'in' && !who.user.support ? (who.user.email ?? who.user.name ?? 'you') : null} />
}

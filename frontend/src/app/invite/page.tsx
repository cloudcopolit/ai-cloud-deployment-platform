import { Suspense } from 'react'

import { ErrorState } from '@/components/app/states'
import { Logo } from '@/components/brand/logo'
import { OtherLanguage } from '@/components/public/other-language'
import { Skeleton } from '@/components/ui/skeleton'
import { BRAND_FONT } from '@/lib/brand-font'
import { getText } from '@/lib/text/server'
import { cn } from '@/lib/utils'
import { whoIsThis } from '@/lib/session'
import { InvitationCard } from './_components/invitation-card'

export async function generateMetadata() {
  const t = await getText()
  return { title: t('Invitation'), robots: { index: false, follow: false }, referrer: 'no-referrer' as const }
}

export default function InvitePage() {
  return (
    <main id="main" className={cn(BRAND_FONT, 'mx-auto flex min-h-svh w-full max-w-md flex-col justify-center gap-6 p-6')}>
      <div className="flex items-center justify-between">
        <Logo className="h-8" />
        <OtherLanguage />
      </div>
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

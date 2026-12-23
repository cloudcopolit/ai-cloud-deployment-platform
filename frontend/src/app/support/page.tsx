import { Logo } from '@/components/brand/logo'
import { BRAND_FONT } from '@/lib/brand-font'
import { cn } from '@/lib/utils'
import { Enter } from './_components/enter'

export const metadata = { title: 'Support', robots: { index: false, follow: false }, referrer: 'no-referrer' as const }

/** Where the operations console leads somebody of CloudPilot who may look at a team (ADR-075). */
export default function SupportPage() {
  return (
    <main id="main" className={cn(BRAND_FONT, 'mx-auto flex min-h-svh w-full max-w-md flex-col justify-center gap-6 p-6')}>
      <Logo className="h-8 self-start" />
      <Enter />
    </main>
  )
}

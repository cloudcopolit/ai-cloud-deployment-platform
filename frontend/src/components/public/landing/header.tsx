import { Search } from 'lucide-react'
import Link from 'next/link'

import { Logo } from '@/components/brand/logo'
import { buttonVariants } from '@/components/ui/button'
import { cn } from '@/lib/utils'
import { useText } from '#text'
import { OtherLanguage } from '../other-language'
import { FinderButton } from './finder-button'
import { PLACES_ON_PAGE } from './places-on-page'
import { ReadSoFar } from './read-so-far'

const LINK = 'inline-flex min-h-9 items-center text-muted-foreground hover:text-foreground'

export function LandingHeader() {
  const t = useText()
  return (
    <header className="sticky top-0 z-20 border-b bg-background">
      <div className="mx-auto flex h-16 max-w-6xl items-center gap-3 px-4 sm:gap-6 sm:px-6">
        <Link href={t.to('/')} aria-label={t('CloudPilot, start page')} className="shrink-0">
          <Logo surface="dark" className="h-7" priority />
        </Link>
        <nav aria-label={t('Pages')} className="ms-4 hidden flex-1 items-center gap-6 text-sm lg:flex">
          {PLACES_ON_PAGE.map(({ id, name }) => (
            <a key={id} href={`#${id}`} className={LINK}>
              {t(name)}
            </a>
          ))}
          <Link href={t.to('/prices')} className={LINK}>
            {t('Prices')}
          </Link>
        </nav>
        <FinderButton className={cn(buttonVariants({ variant: 'outline' }), 'ms-auto gap-2 text-muted-foreground lg:ms-0')}>
          <Search aria-hidden />
          <kbd aria-hidden dir="ltr" className="font-mono text-xs max-sm:hidden">
            Ctrl K
          </kbd>
        </FinderButton>
        <OtherLanguage className="max-sm:hidden" />
        <Link href="/dashboard" className={buttonVariants()}>
          {t('Sign in')}
        </Link>
      </div>
      <ReadSoFar />
    </header>
  )
}

import Link from 'next/link'

import { ThemeToggle } from '@/components/app/theme'
import { Logo } from '@/components/brand/logo'
import { buttonVariants } from '@/components/ui/button'
import { BRAND_FONT } from '@/lib/brand-font'
import type { Plain } from '@/lib/text/say'
import { cn } from '@/lib/utils'
import { useText } from '#text'
import { Footer } from './footer'
import { OtherLanguage } from './other-language'

const LINKS: { href: string; label: Plain }[] = [
  { href: '/#how-it-works', label: 'How it works' },
  { href: '/#places', label: 'AWS or your server' },
  { href: '/#control', label: 'Control' },
  { href: '/prices', label: 'Prices' },
  { href: '/guide', label: 'Guide' }
]

/** Frame of the pages everybody can read. */
export function PublicFrame({ children, here }: { children: React.ReactNode; here?: string }) {
  const t = useText()
  return (
    <div className={cn(BRAND_FONT, 'flex min-h-svh flex-col bg-background text-foreground')}>
      <a
        href="#main"
        className="sr-only z-50 rounded-md bg-foreground text-sm text-background focus:not-sr-only focus:fixed focus:start-3 focus:top-3 focus:px-3 focus:py-2"
      >
        {t('Skip to the content')}
      </a>
      <header className="sticky top-0 z-20 border-b bg-background">
        <div className="mx-auto flex h-16 max-w-6xl items-center gap-3 px-4 sm:gap-6 sm:px-6">
          <Link href={t.to('/')} aria-label={t('CloudPilot, start page')} className="shrink-0">
            <Logo className="h-7" priority />
          </Link>
          <nav aria-label={t('Pages')} className="ms-4 hidden flex-1 items-center gap-6 text-sm md:flex">
            {LINKS.map(({ href, label }) => (
              <Link
                key={href}
                data-section={href.startsWith('/#') || undefined}
                href={t.to(href)}
                aria-current={here === href ? 'page' : undefined}
                className="inline-flex min-h-9 items-center whitespace-nowrap text-muted-foreground hover:text-foreground aria-[current=page]:font-medium aria-[current=page]:text-foreground max-lg:data-section:hidden"
              >
                {t(label)}
              </Link>
            ))}
          </nav>
          <span className="ms-auto flex items-center gap-4 max-sm:hidden">
            <OtherLanguage />
            <ThemeToggle />
          </span>
          <Link href="/dashboard" className={cn(buttonVariants(), 'max-sm:ms-auto')}>
            {t('Sign in')}
          </Link>
        </div>
      </header>
      {children}
      <Footer />
    </div>
  )
}

/** A page of text inside the frame. */
export function PublicPage({ children, here }: { children: React.ReactNode; here?: string }) {
  return (
    <PublicFrame here={here}>
      <main id="main" className="mx-auto w-full max-w-6xl flex-1 px-4 py-10 sm:px-6">
        {children}
      </main>
    </PublicFrame>
  )
}

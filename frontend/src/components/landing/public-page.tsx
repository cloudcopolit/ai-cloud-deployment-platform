import Link from 'next/link'

import { ThemeToggle } from '@/components/app/theme'
import { Logo } from '@/components/brand/logo'
import { Footer } from './footer'

/** Frame of the pages everybody can read. */
export function PublicPage({ link, children }: { link?: { href: string; label: string }; children: React.ReactNode }) {
  return (
    <div className="flex min-h-svh flex-col bg-background text-foreground">
      <header className="sticky top-0 z-20 border-b bg-background/90 backdrop-blur">
        <div className="mx-auto flex h-14 max-w-6xl items-center gap-5 px-4 sm:px-6">
          <Link href="/" aria-label="CloudPilot">
            <Logo className="h-6" />
          </Link>
          {link ? (
            <Link href={link.href} className="text-sm font-medium">
              {link.label}
            </Link>
          ) : null}
          <Link href="/dashboard" className="ml-auto text-sm text-muted-foreground hover:text-foreground">
            Open CloudPilot
          </Link>
          <ThemeToggle />
        </div>
      </header>
      <main id="main" className="mx-auto w-full max-w-6xl flex-1 px-4 py-8 sm:px-6">
        {children}
      </main>
      <Footer />
    </div>
  )
}

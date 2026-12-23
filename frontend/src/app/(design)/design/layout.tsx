import { notFound } from 'next/navigation'

import { ThemeToggle } from '@/components/app/theme'
import { ClockProvider } from '@/components/app/time'
import { Logo } from '@/components/brand/logo'
import { NOW } from './_data/examples'

export const metadata = { title: 'Components', robots: { index: false, follow: false } }

/** The component book, with invented data. It exists only where somebody asks for it. */
export default function DesignLayout({ children }: { children: React.ReactNode }) {
  if (process.env.DESIGN_PREVIEW !== 'true') notFound()
  return (
    <ClockProvider at={NOW} fixed>
      <div className="min-h-svh bg-background text-foreground">
        <a
          href="#main"
          className="sr-only z-50 rounded-md bg-foreground text-sm text-background focus:not-sr-only focus:fixed focus:start-3 focus:top-3 focus:px-3 focus:py-2"
        >
          Skip to the content
        </a>
        <header className="flex h-14 items-center justify-between border-b px-4 sm:px-6">
          <Logo className="h-6" />
          <ThemeToggle />
        </header>
        <main id="main" tabIndex={-1} className="mx-auto max-w-[84rem] space-y-10 px-4 py-6 outline-none sm:px-6">
          {children}
        </main>
      </div>
    </ClockProvider>
  )
}

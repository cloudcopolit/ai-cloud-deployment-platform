import Link from 'next/link'

import { ErrorState } from '@/components/app/states'
import { ThemeToggle } from '@/components/app/theme'
import { ClockProvider } from '@/components/app/time'
import { Logo } from '@/components/brand/logo'
import { QueryProvider } from '@/lib/query/provider'
import { Nav, SignOut } from '~/components/nav'
import { get, getMe, type Schemas } from '~/lib/api'
import { words } from '~/lib/text'

export default async function ConsoleLayout({ children }: { children: React.ReactNode }) {
  const [me, changes] = await Promise.all([getMe(), get<Schemas['ChangeRead'][]>('/changes')])
  if (!me.ok) {
    return (
      <main className="mx-auto max-w-2xl p-6">
        <ErrorState failure={me} />
      </main>
    )
  }
  const waiting = changes.ok ? changes.data.filter((change) => change.may_decide).length : 0
  return (
    <ClockProvider at={new Date().toISOString()}>
      <a
        href="#main"
        className="sr-only z-50 rounded-md bg-foreground text-sm text-background focus:not-sr-only focus:fixed focus:start-3 focus:top-3 focus:px-3 focus:py-2"
      >
        Skip to the content
      </a>
      <div className="flex min-h-svh flex-col text-foreground lg:flex-row">
        <aside className="bg-sidebar max-lg:border-b lg:sticky lg:top-0 lg:h-svh lg:w-60 lg:shrink-0 lg:border-e">
          <Link href="/" aria-label="CloudPilot operations, overview" className="flex h-14 items-center gap-2.5 px-5">
            <Logo className="h-6" priority />
            {/* nobody should take this for the customers' application */}
            <span className="rounded-sm bg-foreground px-1.5 py-0.5 text-xs font-semibold text-background">Operations</span>
          </Link>
          <Nav permissions={me.data.permissions} waiting={waiting} />
        </aside>
        <div className="flex min-w-0 flex-1 flex-col">
          <header className="sticky top-0 z-20 flex min-h-14 flex-wrap items-center gap-3 border-b bg-background px-4 sm:px-6 lg:px-8">
            <span className="me-auto text-sm">
              <span className="font-medium">{me.data.name ?? me.data.login}</span>
              <span className="text-muted-foreground">, {words(me.data.role)}</span>
            </span>
            <ThemeToggle />
            <SignOut />
          </header>
          <main
            id="main"
            tabIndex={-1}
            className="mx-auto w-full max-w-[84rem] flex-1 space-y-8 px-4 py-6 outline-none sm:px-6 lg:px-8"
          >
            <QueryProvider>{children}</QueryProvider>
          </main>
        </div>
      </div>
    </ClockProvider>
  )
}

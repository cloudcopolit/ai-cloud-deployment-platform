import Link from 'next/link'

import { ErrorState } from '@/components/app/states'
import { ThemeToggle } from '@/components/app/theme'
import { Badge } from '@/components/ui/badge'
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
    <div className="flex min-h-svh flex-col md:flex-row">
      <aside className="border-b md:sticky md:top-0 md:h-svh md:w-56 md:shrink-0 md:border-r md:border-b-0">
        <Link href="/" className="flex h-14 items-center gap-2 px-5 font-display text-lg font-semibold">
          CloudPilot <span className="text-muted-foreground">operations</span>
        </Link>
        <Nav permissions={me.data.permissions} waiting={waiting} />
      </aside>
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex min-h-14 flex-wrap items-center justify-end gap-3 border-b px-4 py-2 sm:px-6">
          <span className="mr-auto flex items-center gap-2 text-sm">
            {me.data.name ?? me.data.login} <Badge variant="secondary">{words(me.data.role)}</Badge>
          </span>
          <ThemeToggle />
          <SignOut />
        </header>
        <main id="main" className="mx-auto w-full max-w-7xl flex-1 space-y-8 p-4 sm:p-6 lg:p-8">
          {children}
        </main>
      </div>
    </div>
  )
}

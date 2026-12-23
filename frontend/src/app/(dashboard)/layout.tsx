import Link from 'next/link'
import { cache, Suspense } from 'react'

import { SessionDialog } from '@/components/app/session-dialog'
import { ThemeToggle } from '@/components/app/theme'
import { Logo } from '@/components/brand/logo'
import { Skeleton } from '@/components/ui/skeleton'
import { apiGet } from '@/lib/api/server'
import { Notice } from '@/components/app/states'
import { GitHubAccessSchema, ProjectSchema } from '@/lib/api/schemas'
import { getTeams, signedIn } from '@/lib/session'
import { PendingInvitation } from './_components/pending-invitation'
import { MobileMenu, Sidebar, type NavigationData } from './_components/navigation'

// a customer's pages are never for search engines
export const metadata = { robots: { index: false, follow: false } }

export default function DashboardLayout({ children }: { children: React.ReactNode }) {
  return (
    <div className="flex min-h-svh bg-background text-foreground">
      <Suspense fallback={<SidebarSkeleton />}>
        <SideNavigation />
      </Suspense>
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-20 flex h-14 items-center justify-end gap-3 border-b bg-background/90 px-4 backdrop-blur sm:px-6">
          <Suspense fallback={null}>
            <PhoneNavigation />
          </Suspense>
          <Link href="/dashboard" className="mr-auto md:hidden" aria-label="CloudPilot overview">
            <Logo className="h-6" />
          </Link>
          <Suspense fallback={<Skeleton className="h-6 w-48" />}>
            <GitHubStatus />
          </Suspense>
          <ThemeToggle />
        </header>
        <main id="main" className="mx-auto w-full max-w-7xl flex-1 space-y-6 p-4 sm:p-6 lg:p-8">
          <PendingInvitation />
          <Suspense fallback={null}>
            <PausedTeams />
          </Suspense>
          {children}
        </main>
      </div>
    </div>
  )
}

/** CloudPilot's staff stopped new work of a team: its members learn that, and why, on every page. */
async function PausedTeams() {
  const teams = await getTeams()
  if (!teams.ok) return null
  return teams.data
    .filter((team) => team.paused_reason)
    .map((team) => (
      <Notice key={team.id} tone="warning" title={`CloudPilot paused new work of ${team.name}`}>
        {team.paused_reason} What runs keeps running, and you can still remove it.
      </Notice>
    ))
}

const navigation = cache(async (): Promise<NavigationData> => {
  const who = await signedIn()
  // the page itself says that the API does not answer
  if (who.state === 'unknown') return { user: null, teams: [], projects: [] }
  // Both requests start together (no waterfall).
  const [teams, projects] = await Promise.all([getTeams(), apiGet('/projects', ProjectSchema.array())])
  return {
    user: who.user,
    teams: teams.ok ? teams.data : [],
    projects: projects.ok ? projects.data : []
  }
})

async function SideNavigation() {
  const data = await navigation()
  return (
    <>
      <Sidebar {...data} />
      {data.user ? <SessionDialog userId={data.user.id} /> : null}
    </>
  )
}

async function PhoneNavigation() {
  return <MobileMenu {...(await navigation())} />
}

/** Real GitHub reachability for this deployment; never a decorative "connected" light. */
async function GitHubStatus() {
  const access = await apiGet('/github/access', GitHubAccessSchema)
  if (!access.ok) {
    return (
      <span className="text-xs text-destructive">
        {access.kind === 'offline' ? 'API unreachable' : 'GitHub status unavailable'}
      </span>
    )
  }
  const a = access.data
  // public repositories are read with the token, or anonymously; an App installation only
  // helps for the repositories it covers, and only if it grants permissions
  const mode = a.token_configured ? 'token' : 'anonymous'
  const appUnusable = Boolean(a.app_installations) && a.app_installations_usable === 0
  const low = a.rate_limit_remaining !== null && a.rate_limit_remaining < 10
  return (
    <span
      className={`hidden items-center gap-1.5 rounded-full border px-2.5 py-1 font-mono text-xs sm:inline-flex ${low || appUnusable ? 'border-warning/60 text-warning' : 'text-muted-foreground'}`}
      title={
        appUnusable
          ? 'The CloudPilot GitHub App is installed but grants no repository permissions, so it reads nothing. Grant Contents: read and Metadata: read.'
          : 'How this CloudPilot instance reads public repositories, and the API requests left this hour'
      }
    >
      GitHub: {mode}
      {a.rate_limit_remaining !== null ? ` · ${a.rate_limit_remaining}/${a.rate_limit_limit} req left` : ''}
      {a.app_installations ? ` · App ${appUnusable ? 'installed, no permissions' : `on ${a.app_installations_usable ?? '?'} installation(s)`}` : ''}
    </span>
  )
}

function SidebarSkeleton() {
  return (
    <aside className="hidden min-h-svh w-64 shrink-0 space-y-4 border-r p-4 md:block">
      <Skeleton className="h-8 w-36" />
      <Skeleton className="h-8 w-full" />
      <Skeleton className="h-8 w-full" />
    </aside>
  )
}

import { cookies, headers } from 'next/headers'
import { cache, Suspense } from 'react'
import Link, { Reader } from '@/components/app/link'

import { SessionDialog } from '@/components/app/session-dialog'
import { Notice } from '@/components/app/states'
import { ThemeToggle } from '@/components/app/theme'
import { ClockProvider } from '@/components/app/time'
import { Written } from '@/components/app/written'
import { Skeleton } from '@/components/ui/skeleton'
import { ProjectSchema } from '@/lib/api/schemas'
import { apiGet } from '@/lib/api/server'
import { may } from '@/lib/permissions'
import { QueryProvider } from '@/lib/query/provider'
import { getTeams, signedIn } from '@/lib/session'
import { statusForPages, worthALine } from '@/lib/status'
import { ArabicProductTexts } from '@/lib/text/arabic-texts'
import { asLanguage, hasArabic, LANGUAGE_COOKIE, type Language } from '@/lib/text/language'
import { getText } from '@/lib/text/server'
import { Ask } from './_components/ask'
import { Breadcrumb } from './_components/breadcrumb'
import { GoTo } from './_components/go-to'
import { MobileMenu, Sidebar, type NavigationData } from './_components/navigation'
import { OtherLanguage } from './_components/other-language'
import { PendingInvitation } from './_components/pending-invitation'
import { VisitLine } from './_components/visit-line'

// a customer's pages are never for search engines
export const metadata = { robots: { index: false, follow: false } }

export default async function DashboardLayout({ children }: { children: React.ReactNode }) {
  const t = await getText()
  const page = (
    <ClockProvider at={new Date().toISOString()}>
      <QueryProvider>
        <a
          href="#main"
          className="sr-only z-50 rounded-md bg-foreground text-sm text-background focus:not-sr-only focus:fixed focus:start-3 focus:top-3 focus:px-3 focus:py-2"
        >
          {t('Skip to the content')}
        </a>
        <Suspense fallback={null}>
          <Visit />
        </Suspense>
        <div className="flex min-h-svh bg-background text-foreground xl:in-[[data-ask]]:pe-[26rem]">
          <Suspense fallback={<SidebarSkeleton />}>
            <SideNavigation />
          </Suspense>
          <div className="flex min-w-0 flex-1 flex-col">
            <header className="sticky top-0 z-20 flex h-14 items-center gap-3 border-b bg-background px-4 sm:px-6 lg:px-8 print:hidden">
              <Suspense fallback={<div className="flex-1" />}>
                <TopNavigation />
              </Suspense>
              <div className="max-sm:hidden">
                <OtherLanguage />
              </div>
              <div className="max-sm:hidden">
                <ThemeToggle />
              </div>
            </header>
            <main
              id="main"
              tabIndex={-1}
              className="@container/page mx-auto w-full max-w-[84rem] flex-1 space-y-8 px-4 py-6 outline-none sm:px-6 lg:px-8"
            >
              <PendingInvitation />
              <Suspense fallback={null}>
                <Announced />
              </Suspense>
              <Suspense fallback={null}>
                <PausedTeams />
              </Suspense>
              {children}
            </main>
          </div>
        </div>
      </QueryProvider>
    </ClockProvider>
  )
  return (
    <Reader language={await readerOf(t.language)}>
      {t.language === 'ar' ? <ArabicProductTexts>{page}</ArabicProductTexts> : page}
    </Reader>
  )
}

/** A page that exists in both languages is in the one somebody chose. On the others the last choice
 *  still counts, for the links that lead back. */
async function readerOf(shown: Language): Promise<Language> {
  const page = (await headers()).get('x-page')?.split('?')[0] ?? ''
  return hasArabic(page) ? shown : asLanguage((await cookies()).get(LANGUAGE_COOKIE)?.value)
}

/** Somebody of CloudPilot looks at the team of a customer who allowed it. */
async function Visit() {
  const { user } = await navigation()
  if (!user?.support) return null
  const teams = await getTeams()
  return <VisitLine team={teams.ok ? teams.data[0]?.name : undefined} until={user.support.until} />
}

/** What goes on at CloudPilot itself, so that nobody looks for the fault in their own code. */
async function Announced() {
  const [t, status] = await Promise.all([getText(), statusForPages()])
  if (!status) return null
  return worthALine(status, new Date().getTime()).map((one) => (
    <Notice key={one.id} tone={one.kind === 'INCIDENT' ? 'warning' : 'info'} title={<Written text={one.title} />}>
      <Written text={one.said.at(-1)?.text ?? ''} />{' '}
      <Link href="/status" className="text-foreground underline underline-offset-4">
        {t('Status of CloudPilot')}
      </Link>
    </Notice>
  ))
}

/** CloudPilot's staff stopped new work of a team: its members learn that, and why, on every page. */
async function PausedTeams() {
  const [t, teams] = await Promise.all([getText(), getTeams()])
  if (!teams.ok) return null
  return teams.data
    .filter((team) => team.paused_reason)
    .map((team) =>
      team.unpaid ? (
        <Notice key={team.id} tone="warning" title={t('New work of {team} waits for a payment', { team: team.name })}>
          <Written text={t.known(team.paused_reason ?? '')} />{' '}
          {may(team, 'billing') ? (
            <Link href={`/team/${team.id}?tab=billing`} className="text-foreground underline underline-offset-4">
              {t('Look at the invoice')}
            </Link>
          ) : (
            t('An owner of the team can pay it.')
          )}
        </Notice>
      ) : (
        <Notice key={team.id} tone="warning" title={t('CloudPilot paused new work of {team}', { team: team.name })}>
          <Written text={t.known(team.paused_reason ?? '')} /> {t('What runs keeps running, and you can still remove it.')}
        </Notice>
      )
    )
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
      {data.user && !data.user.support ? <SessionDialog userId={data.user.id} /> : null}
    </>
  )
}

async function TopNavigation() {
  const data = await navigation()
  return (
    <>
      <MobileMenu {...data} />
      <Breadcrumb projects={data.projects} />
      <GoTo teams={data.teams} projects={data.projects} />
      <Ask teams={data.teams} projects={data.projects} />
    </>
  )
}

function SidebarSkeleton() {
  return (
    <aside aria-hidden className="sticky top-0 hidden h-svh w-60 shrink-0 space-y-4 border-e bg-sidebar p-5 lg:block">
      <Skeleton className="h-6 w-32" />
      <Skeleton className="h-9 w-full" />
      <Skeleton className="h-9 w-full" />
    </aside>
  )
}

import { Suspense } from 'react'

import { PageHeader } from '@/components/app/page-header'
import { EmptyState, ErrorState, Notice } from '@/components/app/states'
import { Skeleton } from '@/components/ui/skeleton'
import { OverviewSchema, ProjectSchema, type Overview } from '@/lib/api/schemas'
import { apiGet } from '@/lib/api/server'
import { may } from '@/lib/permissions'
import { getTeams } from '@/lib/session'
import { AttentionList, RecentChanges, WaitingPlans } from './_components/decisions'
import { EnvironmentsTable } from '@/components/deployments/environments-table'
import { NewProject } from './_components/new-project'
import { ProjectsWithoutEnvironment } from './_components/projects-to-set-up'

export const metadata = { title: 'Overview' }

export default function DashboardPage({ searchParams }: { searchParams: Promise<{ gitlab?: string }> }) {
  return (
    <Suspense fallback={<Loading />}>
      <FromGitLab searchParams={searchParams} />
      <Everything />
    </Suspense>
  )
}

/** Whoever comes back from GitLab without a connection learns it here. */
async function FromGitLab({ searchParams }: { searchParams: Promise<{ gitlab?: string }> }) {
  if ((await searchParams).gitlab !== 'failed') return null
  return (
    <Notice tone="warning" title="GitLab was not connected">
      Nothing changed. Start again from the project or the page of your team, and allow CloudPilot when GitLab asks.
    </Notice>
  )
}

const count = (n: number, one: string, many: string) => `${n === 1 ? 'One' : n} ${n === 1 ? one : many}`

/** The page in one sentence, before anybody reads a table. */
function sentence({ waiting, attention, environments }: Overview): string {
  const yours = waiting.filter((plan) => plan.your_decision === 'allowed').length
  const places = new Set(attention.map((item) => item.environment.id)).size
  const parts = [
    yours && `${count(yours, 'plan waits', 'plans wait')} for your decision`,
    places &&
      `${yours ? count(places, 'environment needs', 'environments need').toLowerCase() : count(places, 'environment needs', 'environments need')} a look`
  ].filter(Boolean)
  if (parts.length) return `${parts.join(' and ')}.`
  const watched = environments.filter((row) => row.health.state === 'healthy').length
  if (!environments.length) return 'Nothing runs yet.'
  return watched
    ? `Nothing waits for you. ${count(watched, 'environment answers', 'environments answer')} from outside.`
    : 'Nothing waits for you.'
}

async function Everything() {
  const [teams, projects, overview] = await Promise.all([
    getTeams(),
    apiGet('/projects', ProjectSchema.array()),
    apiGet('/overview', OverviewSchema)
  ])
  const failure = [teams, projects, overview].find((answer) => !answer.ok)
  if (!teams.ok || !projects.ok || !overview.ok) {
    return (
      <>
        <PageHeader title="Overview" />
        {failure && !failure.ok ? <ErrorState failure={failure} /> : null}
      </>
    )
  }
  const mine = teams.data.filter((team) => may(team, 'environments'))
  const page = overview.data
  if (!projects.data.length) {
    return (
      <>
        <PageHeader title="Overview" />
        <EmptyState
          title={mine.length ? 'Start with a project' : 'There is no project yet'}
          action={mine.length ? <NewProject teams={mine} size="lg" /> : null}
        >
          {mine.length
            ? 'A project holds one application. After you connect its repository, CloudPilot reads the code, proposes how to run it and shows the price. Nothing is created before you approve a plan.'
            : 'An admin or owner of your team makes the first one.'}
        </EmptyState>
      </>
    )
  }
  return (
    <>
      <PageHeader title="Overview" description={sentence(page)} actions={mine.length ? <NewProject teams={mine} /> : null} />
      <WaitingPlans plans={page.waiting} />
      <AttentionList items={page.attention} />
      <EnvironmentsTable rows={page.environments} />
      <ProjectsWithoutEnvironment projects={projects.data.filter((project) => !project.environments.length)} />
      <RecentChanges deployments={page.recent} />
    </>
  )
}

function Loading() {
  return (
    <div role="status" className="space-y-8">
      <span className="sr-only">Loading the overview</span>
      <Skeleton className="h-8 w-40" />
      <Skeleton className="h-28 rounded-xl" />
      <Skeleton className="h-64 rounded-xl" />
    </div>
  )
}

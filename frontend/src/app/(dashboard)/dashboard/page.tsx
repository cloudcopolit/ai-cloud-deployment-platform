import type { Metadata } from 'next'
import { Suspense } from 'react'

import { PageHeader } from '@/components/app/page-header'
import { EmptyState, ErrorState, Notice } from '@/components/app/states'
import { Skeleton } from '@/components/ui/skeleton'
import { OverviewSchema, ProjectSchema } from '@/lib/api/schemas'
import { apiGet } from '@/lib/api/server'
import { may } from '@/lib/permissions'
import { getTeams } from '@/lib/session'
import { getText } from '@/lib/text/server'
import { useText } from '#text'
import { WhatChanged, WhatRuns } from '@/components/deployments/live-overview'
import { InOneSentence } from './_components/in-one-sentence'
import { NewProject } from './_components/new-project'
import { ProjectsWithoutEnvironment } from './_components/projects-to-set-up'

export async function generateMetadata(): Promise<Metadata> {
  return { title: (await getText())('Overview') }
}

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
  const t = await getText()
  return (
    <Notice tone="warning" title={t('GitLab was not connected')}>
      {t('Nothing changed. Start again from the project or the page of your team, and allow CloudPilot when GitLab asks.')}
    </Notice>
  )
}

async function Everything() {
  const [t, teams, projects, overview] = await Promise.all([
    getText(),
    getTeams(),
    apiGet('/projects', ProjectSchema.array()),
    apiGet('/overview', OverviewSchema)
  ])
  const failure = [teams, projects, overview].find((answer) => !answer.ok)
  if (!teams.ok || !projects.ok || !overview.ok) {
    return (
      <>
        <PageHeader title={t('Overview')} />
        {failure && !failure.ok ? <ErrorState failure={failure} /> : null}
      </>
    )
  }
  const mine = teams.data.filter((team) => may(team, 'environments'))
  const page = overview.data
  if (!projects.data.length) {
    return (
      <>
        <PageHeader title={t('Overview')} />
        <EmptyState
          title={mine.length ? t('Start with a project') : t('There is no project yet')}
          action={mine.length ? <NewProject teams={mine} size="lg" /> : null}
        >
          {mine.length
            ? t(
                'A project holds one application. After you connect its repository, CloudPilot reads the code, proposes how to run it and shows the price. Nothing is created before you approve a plan.'
              )
            : t('An admin or owner of your team makes the first one.')}
        </EmptyState>
      </>
    )
  }
  return (
    <>
      <PageHeader
        title={t('Overview')}
        description={<InOneSentence initial={page} />}
        actions={mine.length ? <NewProject teams={mine} /> : null}
      />
      <WhatRuns initial={page} />
      <ProjectsWithoutEnvironment projects={projects.data.filter((project) => !project.environments.length)} />
      <WhatChanged initial={page} />
    </>
  )
}

function Loading() {
  const t = useText()
  return (
    <div role="status" className="space-y-8">
      <span className="sr-only">{t('Loading the overview')}</span>
      <Skeleton className="h-8 w-40" />
      <Skeleton className="h-28 rounded-xl" />
      <Skeleton className="h-64 rounded-xl" />
    </div>
  )
}

'use client'

import { ErrorState } from '@/components/app/states'
import { OverviewSchema, type Overview } from '@/lib/api/schemas'
import { useLive } from '@/lib/query/use-live'
import { EnvironmentsTable } from './environments-table'
import { WaitingPlans } from './lazy-plans'
import { AttentionList, RecentChanges } from './overview-lists'

const WHILE_WORK_GOES_ON = { every: 5_000, slowest: 15_000 }
const QUIET = { every: 30_000, slowest: 60_000 }

/** What runs and what waits, for all projects or for one. Parts of a page that ask share the answer. */
export function useOverview(initial: Overview, project?: string) {
  const { data = initial, failure } = useLive({
    path: project ? `/overview?project_id=${project}` : '/overview',
    schema: OverviewSchema,
    initial,
    live: true,
    pace: (now) => (now?.recent.some((one) => !one.terminal) ? WHILE_WORK_GOES_ON : QUIET)
  })
  return { overview: data, failure }
}

/** Decisions first, then trouble, then everything. It looks again by itself: a plan somebody else
 *  approved disappears, and an environment that stopped answering says so. */
export function WhatRuns({ initial, project }: { initial: Overview; project?: string }) {
  const { overview, failure } = useOverview(initial, project)
  return (
    <>
      {failure ? <ErrorState failure={failure} /> : null}
      {overview.waiting.length ? <WaitingPlans plans={overview.waiting} /> : null}
      <AttentionList items={overview.attention} />
      <EnvironmentsTable rows={overview.environments} oneProject={project !== undefined} />
    </>
  )
}

export function WhatChanged({ initial, project }: { initial: Overview; project?: string }) {
  return <RecentChanges deployments={useOverview(initial, project).overview.recent} />
}

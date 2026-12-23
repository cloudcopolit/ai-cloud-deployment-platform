import { Suspense } from 'react'

import { PageHeader } from '@/components/app/page-header'
import { EmptyState, ErrorState } from '@/components/app/states'
import { EnvironmentsTable } from '@/components/deployments/environments-table'
import { Skeleton } from '@/components/ui/skeleton'
import { OverviewSchema } from '@/lib/api/schemas'
import { apiGet } from '@/lib/api/server'
import { projectContext } from '@/lib/project-context'
import { teamPlaces } from '@/lib/team-places'
import { ProjectTabs } from '../_components/project-tabs'
import { NewEnvironment } from './_components/new-environment'

export const metadata = { title: 'Environments' }

export default function EnvironmentsPage({ params }: { params: Promise<{ projectId: string }> }) {
  return (
    <Suspense fallback={<Skeleton className="h-64 w-full rounded-xl" />}>
      <EnvironmentsContent params={params} />
    </Suspense>
  )
}

async function EnvironmentsContent({ params }: { params: Promise<{ projectId: string }> }) {
  const { projectId } = await params
  const context = await projectContext(projectId)
  if (!context.ok) return <ErrorState failure={context} />
  const { project, canAdmin } = context.data
  const [overview, places] = await Promise.all([
    apiGet(`/overview?project_id=${projectId}`, OverviewSchema),
    teamPlaces(project.team_id)
  ])
  const rows = overview.ok ? overview.data.environments : []
  return (
    <>
      <PageHeader
        title="Environments"
        description="Development, staging, production, or any copy you need. Each runs in your AWS account or on your own server."
      />
      <ProjectTabs projectId={projectId} />
      {overview.ok ? null : <ErrorState failure={overview} />}
      <EnvironmentsTable rows={rows} title="Where this project runs" oneProject />
      {canAdmin ? (
        <NewEnvironment projectId={projectId} places={places} taken={rows.map((row) => row.environment.name)} />
      ) : overview.ok && !rows.length ? (
        <EmptyState title="There is no environment yet">An admin or owner of the team can make the first one.</EmptyState>
      ) : null}
    </>
  )
}

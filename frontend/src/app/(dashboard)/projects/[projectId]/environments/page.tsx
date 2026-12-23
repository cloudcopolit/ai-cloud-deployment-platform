import { Suspense } from 'react'

import { PageHeader } from '@/components/app/page-header'
import { ErrorState } from '@/components/app/states'
import { Skeleton } from '@/components/ui/skeleton'
import { EnvironmentSchema } from '@/lib/api/schemas'
import { apiGet } from '@/lib/api/server'
import { projectContext } from '@/lib/project-context'
import { teamPlaces } from '@/lib/team-places'
import { ProjectTabs } from '../_components/project-tabs'
import { EnvironmentsView } from './_components/environments-view'

export const metadata = { title: 'Environments' }

export default function EnvironmentsPage({ params }: { params: Promise<{ projectId: string }> }) {
  return (
    <Suspense fallback={<Skeleton className="h-64 w-full rounded-2xl" />}>
      <EnvironmentsContent params={params} />
    </Suspense>
  )
}

async function EnvironmentsContent({ params }: { params: Promise<{ projectId: string }> }) {
  const { projectId } = await params
  const context = await projectContext(projectId)
  if (!context.ok) return <ErrorState failure={context} />
  const { project, canAdmin } = context.data
  const [environments, places] = await Promise.all([
    apiGet(`/projects/${projectId}/environments`, EnvironmentSchema.array()),
    teamPlaces(project.team_id)
  ])
  return (
    <>
      <PageHeader
        title="Environments"
        crumbs={[
          { label: 'Overview', href: '/dashboard' },
          { label: project.name, href: `/projects/${projectId}` },
          { label: 'Environments' }
        ]}
        description="Development, staging, production, or any copy you need. Each runs in your AWS account or on your own server."
      />
      <ProjectTabs projectId={projectId} />
      {environments.ok ? (
        <EnvironmentsView
          projectId={projectId}
          environments={environments.data}
          places={places}
          canAdmin={canAdmin}
        />
      ) : (
        <ErrorState failure={environments} />
      )}
    </>
  )
}

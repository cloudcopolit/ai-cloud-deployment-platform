import { Suspense } from 'react'

import { PageHeader } from '@/components/app/page-header'
import { ErrorState } from '@/components/app/states'
import { Skeleton } from '@/components/ui/skeleton'
import { DeploymentSummarySchema } from '@/lib/api/schemas'
import { apiGet } from '@/lib/api/server'
import { projectContext } from '@/lib/project-context'
import { ProjectTabs } from '../_components/project-tabs'
import { DeploymentsList } from './_components/deployments-list'

export const metadata = { title: 'Deployments' }

export default function ProjectDeploymentsPage({ params }: { params: Promise<{ projectId: string }> }) {
  return (
    <Suspense fallback={<Skeleton className="h-64 w-full rounded-xl" />}>
      <DeploymentsContent params={params} />
    </Suspense>
  )
}

async function DeploymentsContent({ params }: { params: Promise<{ projectId: string }> }) {
  const { projectId } = await params
  const [context, deployments] = await Promise.all([
    projectContext(projectId),
    apiGet(`/projects/${projectId}/deployments`, DeploymentSummarySchema.array())
  ])
  if (!context.ok) return <ErrorState failure={context} />
  return (
    <>
      <PageHeader title="Deployments" description="Every release, promotion and way back, newest first." />
      <ProjectTabs projectId={projectId} />
      {deployments.ok ? <DeploymentsList deployments={deployments.data} /> : <ErrorState failure={deployments} />}
    </>
  )
}

import { Suspense } from 'react'

import { PageHeader } from '@/components/app/page-header'
import { ErrorState } from '@/components/app/states'
import { Skeleton } from '@/components/ui/skeleton'
import { apiGet } from '@/lib/api/server'
import { DeploymentSchema, ProjectSchema } from '@/lib/api/schemas'
import { DeploymentsList } from './_components/deployments-list'

export const metadata = { title: 'Deployments' }

export default function ProjectDeploymentsPage({ params }: { params: Promise<{ projectId: string }> }) {
  return (
    <Suspense fallback={<Skeleton className="h-64 w-full rounded-2xl" />}>
      <DeploymentsContent params={params} />
    </Suspense>
  )
}

async function DeploymentsContent({ params }: { params: Promise<{ projectId: string }> }) {
  const { projectId } = await params
  const [project, deployments] = await Promise.all([
    apiGet(`/projects/${projectId}`, ProjectSchema),
    apiGet(`/projects/${projectId}/deployments`, DeploymentSchema.array())
  ])
  if (!project.ok) return <ErrorState failure={project} />
  if (!deployments.ok) return <ErrorState failure={deployments} />

  return (
    <>
      <PageHeader
        title="Deployments"
        crumbs={[
          { label: 'Overview', href: '/dashboard' },
          { label: project.data.name, href: `/projects/${projectId}` },
          { label: 'Deployments' }
        ]}
        description="Staging and production plans, immutable digest promotions, and approval-gated rollback plans."
      />
      <DeploymentsList projectId={projectId} deployments={deployments.data} />
    </>
  )
}

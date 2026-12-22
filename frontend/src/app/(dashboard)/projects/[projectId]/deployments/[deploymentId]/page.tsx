import { Suspense } from 'react'

import { PageHeader } from '@/components/app/page-header'
import { ErrorState } from '@/components/app/states'
import { Skeleton } from '@/components/ui/skeleton'
import { AuditEntrySchema, DeploymentSchema, EnvironmentSchema } from '@/lib/api/schemas'
import { apiGet } from '@/lib/api/server'
import { shortId } from '@/lib/deployments/helpers'
import { formatRelative } from '@/lib/format'
import { projectContext } from '@/lib/project-context'
import { DeploymentLive } from './_components/deployment-live'

export const metadata = { title: 'Deployment' }

type Params = Promise<{ projectId: string; deploymentId: string }>

const TITLE = { release: 'Deployment', promotion: 'Promotion', rollback: 'Rollback' } as const

export default function DeploymentPage({ params }: { params: Params }) {
  return (
    <Suspense fallback={<Skeleton className="h-[32rem] w-full rounded-2xl" />}>
      <DeploymentContent params={params} />
    </Suspense>
  )
}

async function DeploymentContent({ params }: { params: Params }) {
  const { projectId, deploymentId } = await params
  const [deployment, audit, context, environments] = await Promise.all([
    apiGet(`/deployments/${deploymentId}`, DeploymentSchema),
    apiGet(`/deployments/${deploymentId}/audit`, AuditEntrySchema.array()),
    projectContext(projectId),
    apiGet(`/projects/${projectId}/environments`, EnvironmentSchema.array())
  ])
  if (!deployment.ok) return <ErrorState failure={deployment} />
  if (!context.ok) return <ErrorState failure={context} />
  const { project, canAdmin } = context.data
  const name = `${TITLE[deployment.data.kind]} ${shortId(deployment.data.id)}`

  return (
    <>
      <PageHeader
        title={name}
        crumbs={[
          { label: 'Overview', href: '/dashboard' },
          { label: project.name, href: `/projects/${projectId}` },
          { label: 'Deployments', href: `/projects/${projectId}/deployments` },
          { label: name }
        ]}
        description={`To ${deployment.data.environment.name}, requested ${formatRelative(deployment.data.created_at)}`}
      />
      <DeploymentLive
        initial={deployment.data}
        initialAudit={audit.ok ? audit.data : []}
        environments={environments.ok ? environments.data : []}
        canAdmin={canAdmin}
      />
    </>
  )
}

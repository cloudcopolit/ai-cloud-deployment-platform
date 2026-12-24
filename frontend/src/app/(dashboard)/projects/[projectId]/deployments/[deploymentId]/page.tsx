import type { Metadata } from 'next'
import { Suspense } from 'react'

import { ErrorState } from '@/components/app/states'
import { Skeleton } from '@/components/ui/skeleton'
import { AuditEntrySchema, DeploymentSchema, EnvironmentSchema } from '@/lib/api/schemas'
import { apiGet } from '@/lib/api/server'
import { projectContext } from '@/lib/project-context'
import { getText } from '@/lib/text/server'
import { useText } from '#text'
import { DeploymentPageView } from './_components/deployment-page'

export async function generateMetadata(): Promise<Metadata> {
  return { title: (await getText())('Deployment') }
}

type Params = Promise<{ projectId: string; deploymentId: string }>

export default function DeploymentPage({ params }: { params: Params }) {
  const t = useText()
  return (
    <Suspense
      fallback={
        <div role="status" className="space-y-6">
          <span className="sr-only">{t('Loading the deployment')}</span>
          <Skeleton className="h-8 w-80 max-w-full" />
          <Skeleton className="h-20 rounded-xl" />
          <Skeleton className="h-80 rounded-xl" />
        </div>
      }
    >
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
  return (
    <DeploymentPageView
      initial={deployment.data}
      initialAudit={audit.ok ? audit.data : []}
      project={context.data.project.name}
      environments={environments.ok ? environments.data : []}
    />
  )
}

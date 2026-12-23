import { Suspense } from 'react'

import { ErrorState } from '@/components/app/states'
import { ProductionBand } from '@/components/deployments/badges'
import { Skeleton } from '@/components/ui/skeleton'
import {
  AlertsSchema,
  DeliveryOverviewSchema,
  DeploymentSchema,
  DeploymentSummarySchema,
  DomainSchema,
  EnvironmentSchema,
  EstimateSchema,
  OverviewSchema,
  VariablesSchema
} from '@/lib/api/schemas'
import { apiGet } from '@/lib/api/server'
import { projectContext } from '@/lib/project-context'
import { teamPlaces } from '@/lib/team-places'
import { EnvironmentHeader } from './_components/environment-header'
import { EnvironmentTabs } from './_components/environment-tabs'
import { tabFrom } from './_components/tabs'

export const metadata = { title: 'Environment' }

type Params = Promise<{ projectId: string; environmentId: string }>
type Search = Promise<{ tab?: string }>

export default function EnvironmentPage({ params, searchParams }: { params: Params; searchParams: Search }) {
  return (
    <Suspense
      fallback={
        <div role="status" className="space-y-6">
          <span className="sr-only">Loading the environment</span>
          <Skeleton className="h-9 w-72" />
          <Skeleton className="h-20 rounded-xl" />
          <Skeleton className="h-64 rounded-xl" />
        </div>
      }
    >
      <EnvironmentContent params={params} searchParams={searchParams} />
    </Suspense>
  )
}

async function EnvironmentContent({ params, searchParams }: { params: Params; searchParams: Search }) {
  const [{ projectId, environmentId }, { tab }] = await Promise.all([params, searchParams])
  const path = `/environments/${environmentId}`
  const [context, environment, overview, estimate, delivery, variables, domain, alerts, deployments] = await Promise.all([
    projectContext(projectId),
    apiGet(path, EnvironmentSchema),
    apiGet(`/overview?project_id=${projectId}`, OverviewSchema),
    apiGet(`${path}/estimate`, EstimateSchema),
    apiGet(`${path}/delivery`, DeliveryOverviewSchema),
    apiGet(`${path}/variables`, VariablesSchema),
    apiGet(`${path}/domain`, DomainSchema.nullable()),
    apiGet(`${path}/alerts`, AlertsSchema),
    apiGet(`/projects/${projectId}/deployments?environment_id=${environmentId}`, DeploymentSummarySchema.array())
  ])
  if (!context.ok) return <ErrorState failure={context} />
  if (!environment.ok) return <ErrorState failure={environment} />
  const e = environment.data
  const { project } = context.data
  const [places, live] = await Promise.all([
    teamPlaces(project.team_id, project.client_id),
    e.live_deployment_id ? apiGet(`/deployments/${e.live_deployment_id}`, DeploymentSchema) : null
  ])
  const page = overview.ok ? overview.data : null

  return (
    <>
      {e.size === 'production' ? <ProductionBand /> : null}
      <EnvironmentHeader
        environment={e}
        project={project.name}
        deployments={deployments.ok ? deployments.data : []}
        followsCode={delivery.ok && delivery.data.repository !== null}
      />
      <EnvironmentTabs
        environment={e}
        teamId={project.team_id}
        row={page?.environments.find((one) => one.environment.id === e.id) ?? null}
        waiting={page?.waiting.find((plan) => plan.environment.id === e.id) ?? null}
        attention={page?.attention.filter((item) => item.environment.id === e.id) ?? []}
        live={live?.ok ? live.data : null}
        estimate={estimate.ok ? estimate.data : null}
        delivery={delivery}
        variables={variables}
        domain={domain}
        alerts={alerts}
        deployments={deployments.ok ? deployments.data : []}
        places={places}
        initialTab={tabFrom(tab)}
      />
    </>
  )
}

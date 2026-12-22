import { Suspense } from 'react'

import { PageHeader } from '@/components/app/page-header'
import { ErrorState } from '@/components/app/states'
import { EnvironmentBadge } from '@/components/deployments/badges'
import { Skeleton } from '@/components/ui/skeleton'
import {
  AwsAccountSchema,
  DeliveryOverviewSchema,
  DeploymentSummarySchema,
  DomainSchema,
  EnvironmentSchema,
  EstimateSchema,
  VariablesSchema
} from '@/lib/api/schemas'
import { apiGet } from '@/lib/api/server'
import { projectContext } from '@/lib/project-context'
import { EnvironmentTabs } from './_components/environment-tabs'
import { tabFrom } from './_components/tabs'

export const metadata = { title: 'Environment' }

type Params = Promise<{ projectId: string; environmentId: string }>
type Search = Promise<{ tab?: string }>

export default function EnvironmentPage({ params, searchParams }: { params: Params; searchParams: Search }) {
  return (
    <Suspense fallback={<Skeleton className="h-96 w-full rounded-2xl" />}>
      <EnvironmentContent params={params} searchParams={searchParams} />
    </Suspense>
  )
}

async function EnvironmentContent({ params, searchParams }: { params: Params; searchParams: Search }) {
  const [{ projectId, environmentId }, { tab }] = await Promise.all([params, searchParams])
  const path = `/environments/${environmentId}`
  const [context, environment, estimate, delivery, variables, domain, deployments] = await Promise.all([
    projectContext(projectId),
    apiGet(path, EnvironmentSchema),
    apiGet(`${path}/estimate`, EstimateSchema),
    apiGet(`${path}/delivery`, DeliveryOverviewSchema),
    apiGet(`${path}/variables`, VariablesSchema),
    apiGet(`${path}/domain`, DomainSchema.nullable()),
    apiGet(`/projects/${projectId}/deployments?environment_id=${environmentId}`, DeploymentSummarySchema.array())
  ])
  if (!context.ok) return <ErrorState failure={context} />
  if (!environment.ok) return <ErrorState failure={environment} />
  const e = environment.data
  const accounts = await apiGet(`/teams/${context.data.project.team_id}/aws-accounts`, AwsAccountSchema.array())

  return (
    <>
      <PageHeader
        title={e.name}
        crumbs={[
          { label: 'Overview', href: '/dashboard' },
          { label: context.data.project.name, href: `/projects/${projectId}` },
          { label: 'Environments', href: `/projects/${projectId}/environments` },
          { label: e.name }
        ]}
        description={
          <span className="flex flex-wrap items-center gap-2">
            <EnvironmentBadge name={e.size} size={e.size} />
            {e.protected ? 'Protected: it cannot be destroyed until an owner lifts the protection.' : null}
          </span>
        }
      />
      <EnvironmentTabs
        environment={e}
        estimate={estimate.ok ? estimate.data : null}
        delivery={delivery}
        variables={variables}
        domain={domain}
        deployments={deployments.ok ? deployments.data : []}
        accounts={accounts.ok ? accounts.data.filter((a) => a.status === 'ACTIVE') : []}
        canAdmin={context.data.canAdmin}
        isOwner={context.data.isOwner}
        initialTab={tabFrom(tab)}
      />
    </>
  )
}

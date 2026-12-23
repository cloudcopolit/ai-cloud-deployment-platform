'use client'

import { EmptyState, ErrorState, Notice } from '@/components/app/states'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import type { ApiResult } from '@/lib/api/result'
import type {
  DeliveryOverview,
  DeploymentSummary,
  Domain,
  Environment,
  Estimate,
  Variables
} from '@/lib/api/schemas'
import { may } from '@/lib/permissions'
import type { Places } from '@/lib/places'
import { DeliveryPanel } from './delivery-panel'
import { DomainPanel } from './domain-panel'
import { LogsPanel } from './logs-panel'
import { MetricsPanel } from './metrics-panel'
import { OverviewPanel } from './overview-panel'
import { SettingsForm } from './settings-form'
import { TABS, type TabName } from './tabs'
import { VariablesPanel } from './variables-panel'

const LABEL: Record<TabName, string> = {
  overview: 'Overview',
  logs: 'Logs',
  metrics: 'Metrics',
  delivery: 'New code',
  variables: 'Variables and secrets',
  settings: 'Size and access',
  domain: 'Domain'
}

/** Logs and numbers exist while something runs, for people who may see them. */
function WhereItRuns({ environment, children }: { environment: Environment; children: React.ReactNode }) {
  if (!may(environment, 'details')) {
    return <Notice title="Logs and metrics are hidden">{environment.name} is restricted. An admin can give you a role in it.</Notice>
  }
  if (!environment.has_infrastructure) return <EmptyState title="Nothing runs here yet">They appear after the first deployment.</EmptyState>
  return children
}

export function EnvironmentTabs({
  environment,
  estimate,
  delivery,
  variables,
  domain,
  deployments,
  places,
  initialTab
}: {
  environment: Environment
  estimate: Estimate | null
  delivery: ApiResult<DeliveryOverview>
  variables: ApiResult<Variables>
  domain: ApiResult<Domain | null>
  deployments: DeploymentSummary[]
  places: Places
  initialTab: TabName
}) {
  const canAdmin = may(environment, 'environments')
  // the address keeps the tab, so a link or a reload opens the same one
  function remember(tab: string) {
    window.history.replaceState(null, '', tab === 'overview' ? window.location.pathname : `?tab=${tab}`)
  }

  return (
    <Tabs defaultValue={initialTab} onValueChange={remember}>
      <TabsList aria-label="Environment">
        {TABS.map((tab) => (
          <TabsTrigger key={tab} value={tab}>
            {LABEL[tab]}
          </TabsTrigger>
        ))}
      </TabsList>
      <TabsContent value="overview">
        <OverviewPanel
          environment={environment}
          pendingVariables={variables.ok && variables.data.pending}
          deployments={deployments}
        />
      </TabsContent>
      <TabsContent value="logs">
        <WhereItRuns environment={environment}>
          <LogsPanel environment={environment} />
        </WhereItRuns>
      </TabsContent>
      <TabsContent value="metrics">
        <WhereItRuns environment={environment}>
          <MetricsPanel environment={environment} />
        </WhereItRuns>
      </TabsContent>
      <TabsContent value="delivery">
        {delivery.ok ? (
          <DeliveryPanel
            projectId={environment.project_id}
            environmentId={environment.id}
            environmentName={environment.name}
            initial={delivery.data}
            canAdmin={canAdmin}
            canDeploy={may(environment, 'deploy')}
          />
        ) : (
          <ErrorState failure={delivery} />
        )}
      </TabsContent>
      <TabsContent value="variables">
        {variables.ok ? (
          <VariablesPanel environmentId={environment.id} initial={variables.data} canAdmin={may(environment, 'variables')} />
        ) : (
          <ErrorState failure={variables} />
        )}
      </TabsContent>
      <TabsContent value="settings">
        <SettingsForm
          key={environment.updated_at}
          environment={environment}
          estimate={estimate}
          places={places}
          canAdmin={canAdmin}
          isOwner={may(environment, 'own')}
        />
      </TabsContent>
      <TabsContent value="domain">
        {domain.ok ? (
          <DomainPanel
            environmentId={environment.id}
            initial={domain.data}
            onServer={environment.server_id !== null}
            canAdmin={canAdmin}
          />
        ) : (
          <ErrorState failure={domain} />
        )}
      </TabsContent>
    </Tabs>
  )
}

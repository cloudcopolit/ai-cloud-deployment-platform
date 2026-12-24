'use client'

import { useState } from 'react'

import { EmptyState, ErrorState, Notice } from '@/components/app/states'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import type { ApiResult } from '@/lib/api/result'
import type {
  Alerts,
  Attention,
  DeliveryOverview,
  Deployment,
  DeploymentSummary,
  Domain,
  Environment,
  EnvironmentOverview,
  Estimate,
  Variables,
  WaitingPlan
} from '@/lib/api/schemas'
import { may } from '@/lib/permissions'
import type { Places } from '@/lib/places'
import { AdvicePanel } from './advice-panel'
import { AlertsPanel } from './alerts-panel'
import { DeliveryPanel } from './delivery-panel'
import { DomainPanel } from './domain-panel'
import { LogsPanel } from './logs-panel'
import { MetricsPanel } from './metrics-panel'
import { OverviewPanel } from './overview-panel'
import { SettingsForm } from './settings-form'
import { PreviewsPanel } from './previews-panel'
import { PipelinesPanel } from './pipelines-panel'
import { HoursPanel } from './hours-panel'
import { PREVIEW_TABS, TABS, type TabName } from './tabs'
import { VariablesPanel } from './variables-panel'

const LABEL: Record<TabName, string> = {
  overview: 'Overview',
  logs: 'Logs',
  metrics: 'Metrics',
  alerts: 'Alerts',
  delivery: 'New code',
  variables: 'Variables',
  settings: 'Size and access',
  domain: 'Domain'
}

/** Logs and numbers exist while something runs, for people who may see them. */
function WhereItRuns({ environment, children }: { environment: Environment; children: React.ReactNode }) {
  if (!may(environment, 'details')) {
    return (
      <Notice title="Logs and metrics are hidden">{environment.name} is restricted. An admin can give you a role in it.</Notice>
    )
  }
  if (!environment.has_infrastructure)
    return <EmptyState title="Nothing runs here yet">They appear after the first deployment.</EmptyState>
  return children
}

export function EnvironmentTabs({
  environment,
  teamId,
  row,
  waiting,
  attention,
  live,
  alerts,
  estimate,
  delivery,
  variables,
  domain,
  deployments,
  places,
  initialTab
}: {
  environment: Environment
  teamId: string
  row: EnvironmentOverview | null
  waiting: WaitingPlan | null
  attention: Attention[]
  live: Deployment | null
  alerts: ApiResult<Alerts>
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
  const [shown, setShown] = useState<TabName>(initialTab)
  function remember(tab: string) {
    setShown(tab as TabName)
    window.history.replaceState(null, '', tab === 'overview' ? window.location.pathname : `?tab=${tab}`)
  }

  // the copy for a pull request takes everything else from the environment it was made from
  const tabs = environment.preview ? PREVIEW_TABS : TABS
  return (
    <Tabs value={tabs.includes(shown) ? shown : 'overview'} onValueChange={remember}>
      <TabsList aria-label="Parts of this environment">
        {tabs.map((tab) => (
          <TabsTrigger key={tab} value={tab}>
            {LABEL[tab]}
            {tab === 'alerts' && environment.open_alerts ? (
              <span className="rounded-full bg-destructive px-1.5 text-xs font-semibold text-background">
                {environment.open_alerts}
                <span className="sr-only"> open</span>
              </span>
            ) : null}
          </TabsTrigger>
        ))}
      </TabsList>
      <TabsContent value="overview">
        <OverviewPanel
          environment={environment}
          row={row}
          waiting={waiting}
          attention={attention}
          live={live}
          open={remember}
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
      <TabsContent value="alerts">
        {alerts.ok ? (
          <AlertsPanel environment={environment} teamId={teamId} alerts={alerts.data} canAdmin={canAdmin} />
        ) : (
          <ErrorState failure={alerts} />
        )}
      </TabsContent>
      <TabsContent value="delivery">
        {delivery.ok ? (
          <div className="space-y-6">
            <DeliveryPanel
              projectId={environment.project_id}
              environmentId={environment.id}
              environmentName={environment.name}
              initial={delivery.data}
              canAdmin={canAdmin}
              canDeploy={may(environment, 'deploy')}
            />
            {delivery.data.repository ? (
              <div className="grid items-start gap-6 wide:grid-cols-[minmax(0,1fr)_28rem]">
                <PreviewsPanel environment={environment} />
                <PipelinesPanel environment={environment} />
              </div>
            ) : null}
          </div>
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
      <TabsContent value="settings" className="space-y-6">
        {environment.has_infrastructure && may(environment, 'details') ? <AdvicePanel environment={environment} /> : null}
        <SettingsForm
          environment={environment}
          estimate={estimate}
          places={places}
          canAdmin={canAdmin}
          isOwner={may(environment, 'own')}
        />
        <div className="mt-6 grid gap-x-10 wide:grid-cols-[minmax(0,1fr)_22rem]">
          <HoursPanel environment={environment} />
        </div>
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

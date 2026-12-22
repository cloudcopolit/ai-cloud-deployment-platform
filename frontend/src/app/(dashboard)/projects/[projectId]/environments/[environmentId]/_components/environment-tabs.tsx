'use client'

import { ErrorState } from '@/components/app/states'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import type { ApiResult } from '@/lib/api/result'
import type { AwsAccount, DeploymentSummary, Domain, Environment, Estimate, Variables } from '@/lib/api/schemas'
import { DomainPanel } from './domain-panel'
import { OverviewPanel } from './overview-panel'
import { SettingsForm } from './settings-form'
import { TABS, type TabName } from './tabs'
import { VariablesPanel } from './variables-panel'

const LABEL: Record<TabName, string> = {
  overview: 'Overview',
  variables: 'Variables and secrets',
  settings: 'Size and access',
  domain: 'Domain'
}

export function EnvironmentTabs({
  environment,
  estimate,
  variables,
  domain,
  deployments,
  accounts,
  canAdmin,
  isOwner,
  initialTab
}: {
  environment: Environment
  estimate: Estimate | null
  variables: ApiResult<Variables>
  domain: ApiResult<Domain | null>
  deployments: DeploymentSummary[]
  accounts: AwsAccount[]
  canAdmin: boolean
  isOwner: boolean
  initialTab: TabName
}) {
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
          canAdmin={canAdmin}
        />
      </TabsContent>
      <TabsContent value="variables">
        {variables.ok ? (
          <VariablesPanel environmentId={environment.id} initial={variables.data} canAdmin={canAdmin} />
        ) : (
          <ErrorState failure={variables} />
        )}
      </TabsContent>
      <TabsContent value="settings">
        <SettingsForm
          key={environment.updated_at}
          environment={environment}
          estimate={estimate}
          accounts={accounts}
          canAdmin={canAdmin}
          isOwner={isOwner}
        />
      </TabsContent>
      <TabsContent value="domain">
        {domain.ok ? (
          <DomainPanel environmentId={environment.id} initial={domain.data} canAdmin={canAdmin} />
        ) : (
          <ErrorState failure={domain} />
        )}
      </TabsContent>
    </Tabs>
  )
}

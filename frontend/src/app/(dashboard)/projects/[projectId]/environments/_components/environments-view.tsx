'use client'

import Link from 'next/link'
import { useRouter } from 'next/navigation'
import { useState } from 'react'
import { Lock, Plus } from 'lucide-react'

import { EmptyState } from '@/components/app/states'
import { DeploymentBadge, EnvironmentBadge } from '@/components/deployments/badges'
import { EnvironmentForm } from '@/components/deployments/environment-form'
import { Panel } from '@/components/deployments/panel'
import { Button } from '@/components/ui/button'
import type { Environment } from '@/lib/api/schemas'
import type { Places } from '@/lib/places'

function EnvironmentCard({ environment: e }: { environment: Environment }) {
  return (
    <li className="rounded-2xl border bg-card transition-colors hover:bg-muted/30">
      <Link href={`/projects/${e.project_id}/environments/${e.id}`} className="block space-y-3 p-4">
        <span className="flex items-center justify-between gap-2">
          <EnvironmentBadge name={e.name} size={e.size} />
          {e.protected ? (
            <Lock className="size-4 text-muted-foreground" aria-label="Protected from deletion" />
          ) : null}
        </span>
        <span className="block truncate text-sm">
          {e.url ? <span className="font-mono text-xs">{e.url}</span> : 'Not running'}
        </span>
        <span className="flex items-center justify-between gap-2 text-xs text-muted-foreground">
          <span>
            {e.settings.access === 'public' ? 'Open to everyone' : 'Only listed addresses'} · budget $
            {e.settings.monthly_budget_usd}
          </span>
          {e.latest_deployment_status ? (
            <span className="flex shrink-0 items-center gap-1.5">
              <span className="sr-only">Latest deployment:</span>
              <DeploymentBadge status={e.latest_deployment_status} />
            </span>
          ) : null}
        </span>
      </Link>
    </li>
  )
}

export function EnvironmentsView({
  projectId,
  environments,
  places,
  canAdmin
}: {
  projectId: string
  environments: Environment[]
  places: Places
  canAdmin: boolean
}) {
  const router = useRouter()
  const [creating, setCreating] = useState(environments.length === 0)
  return (
    <div className="space-y-6">
      {environments.length ? (
        <ul className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
          {environments.map((e) => (
            <EnvironmentCard key={e.id} environment={e} />
          ))}
        </ul>
      ) : canAdmin ? null : (
        <EmptyState title="No environments yet">An admin or owner of the team can create the first one.</EmptyState>
      )}
      {!canAdmin ? null : creating ? (
        <Panel
          title={environments.length ? 'New environment' : 'Create your first environment'}
          description="One running copy of this project: its own address, database, variables and price."
        >
          <EnvironmentForm
            projectId={projectId}
            places={places}
            taken={environments.map((e) => e.name)}
            onCreated={(created) => router.push(`/projects/${projectId}/environments/${created.id}`)}
          />
        </Panel>
      ) : (
        <Button type="button" variant="outline" onClick={() => setCreating(true)}>
          <Plus aria-hidden /> New environment
        </Button>
      )}
    </div>
  )
}

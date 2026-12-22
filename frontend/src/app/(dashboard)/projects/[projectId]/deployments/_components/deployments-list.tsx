'use client'

import { useState } from 'react'

import { EmptyState } from '@/components/app/states'
import { DeploymentRow } from '@/components/deployments/deployment-row'
import type { DeploymentSummary, Environment } from '@/lib/api/schemas'
import { filterDeployments } from '@/lib/deployments/helpers'
import { cn } from '@/lib/utils'

export function DeploymentsList({
  deployments,
  environments
}: {
  deployments: DeploymentSummary[]
  environments: Environment[]
}) {
  const [filter, setFilter] = useState('all')
  const visible = filterDeployments(deployments, filter)
  const filters = [
    { id: 'all', label: 'All' },
    ...environments.map((e) => ({ id: e.id, label: e.name })),
    { id: 'failed', label: 'Failed' }
  ]

  return (
    <div className="space-y-4">
      <div role="group" aria-label="Show deployments" className="flex flex-wrap gap-2">
        {filters.map((f) => (
          <button
            key={f.id}
            type="button"
            aria-pressed={filter === f.id}
            onClick={() => setFilter(f.id)}
            className={cn(
              'rounded-full border px-3 py-1 text-xs font-medium transition-colors',
              filter === f.id
                ? 'border-primary bg-primary/10 text-foreground'
                : 'border-input bg-background text-muted-foreground hover:bg-muted/50'
            )}
          >
            {f.label} ({filterDeployments(deployments, f.id).length})
          </button>
        ))}
      </div>
      {visible.length === 0 ? (
        <EmptyState title="Nothing here yet">
          {filter === 'all'
            ? 'Open an architecture and choose “Deploy this architecture”.'
            : 'No deployment matches this filter.'}
        </EmptyState>
      ) : (
        <ul className="divide-y rounded-xl border bg-card">
          {visible.map((d) => (
            <DeploymentRow key={d.id} deployment={d} />
          ))}
        </ul>
      )}
    </div>
  )
}

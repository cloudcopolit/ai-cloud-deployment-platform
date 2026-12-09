'use client'

import Link from 'next/link'
import { useState } from 'react'

import { EmptyState } from '@/components/app/states'
import type { Deployment } from '@/lib/api/schemas'
import {
  type DeploymentHistoryFilter,
  environmentLabel,
  filterDeployments,
  shortDigest,
  shortId
} from '@/lib/deployments/helpers'
import { formatRelative } from '@/lib/format'
import { cn } from '@/lib/utils'

const FILTERS: { id: DeploymentHistoryFilter; label: string }[] = [
  { id: 'all', label: 'All' },
  { id: 'staging', label: 'Staging' },
  { id: 'production', label: 'Production' },
  { id: 'failed', label: 'Failed' }
]

export function DeploymentsList({
  projectId,
  deployments
}: {
  projectId: string
  deployments: Deployment[]
}) {
  const [filter, setFilter] = useState<DeploymentHistoryFilter>('all')
  const visible = filterDeployments(deployments, filter)

  return (
    <div className="space-y-4">
      <div role="tablist" aria-label="Filter deployments" className="flex flex-wrap gap-2">
        {FILTERS.map((f) => {
          const count = filterDeployments(deployments, f.id).length
          const active = filter === f.id
          return (
            <button
              key={f.id}
              type="button"
              role="tab"
              aria-selected={active}
              onClick={() => setFilter(f.id)}
              className={cn(
                'rounded-full border px-3 py-1 text-xs font-medium transition-colors',
                active
                  ? 'border-primary bg-primary/10 text-foreground'
                  : 'border-input bg-background text-muted-foreground hover:bg-muted/50'
              )}
            >
              {f.label} ({count})
            </button>
          )
        })}
      </div>

      {visible.length === 0 ? (
        <EmptyState title="No matching deployments">
          {filter === 'all'
            ? 'Create a staging deployment from any automated architecture version.'
            : `No ${filter} deployments recorded for this project yet.`}
        </EmptyState>
      ) : (
        <ul className="divide-y rounded-xl border bg-card">
          {visible.map((d) => {
            const envTone =
              d.environment === 'production'
                ? 'border-warning/60 bg-warning/10 text-warning'
                : d.environment === 'staging'
                  ? 'border-info/50 bg-info/10 text-info'
                  : 'border-border-strong bg-muted text-muted-foreground'
            return (
              <li key={d.id}>
                <Link
                  href={`/projects/${projectId}/deployments/${d.id}`}
                  className="flex flex-wrap items-center justify-between gap-3 p-4 hover:bg-muted/40"
                >
                  <div className="min-w-0 space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-mono text-sm font-semibold">{shortId(d.id)}</span>
                      <span
                        className={cn(
                          'inline-flex items-center rounded-full border px-2 py-0.5 font-mono text-[10px] font-semibold',
                          envTone
                        )}
                      >
                        {environmentLabel(d.environment)}
                      </span>
                      <span className="rounded-full border border-border-strong px-2 py-0.5 text-[11px] font-medium">
                        {d.status}
                      </span>
                    </div>
                    <p className="font-mono text-xs text-muted-foreground">
                      digest {shortDigest(d.image_uri)} · {d.region ?? '—'}
                    </p>
                    {d.promoted_from_id ? (
                      <p className="text-xs text-info">
                        Promoted from staging deployment <span className="font-mono">{shortId(d.promoted_from_id)}</span>
                      </p>
                    ) : null}
                    {d.rolled_back_from_id ? (
                      <p className="text-xs text-warning">
                        Rollback of deployment <span className="font-mono">{shortId(d.rolled_back_from_id)}</span>
                      </p>
                    ) : null}
                  </div>
                  <span className="shrink-0 text-xs text-muted-foreground">{formatRelative(d.created_at)}</span>
                </Link>
              </li>
            )
          })}
        </ul>
      )}
    </div>
  )
}

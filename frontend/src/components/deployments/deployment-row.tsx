import Link from 'next/link'

import { DeploymentBadge, EnvironmentBadge } from '@/components/deployments/badges'
import type { DeploymentSummary } from '@/lib/api/schemas'
import { formatRelative, formatUsd, shortSha } from '@/lib/format'

const KIND = { release: 'Release', promotion: 'Promotion', rollback: 'Rollback' } as const

export function DeploymentRow({ deployment: d, showEnvironment = true }: { deployment: DeploymentSummary; showEnvironment?: boolean }) {
  return (
    <li>
      <Link
        href={`/projects/${d.project_id}/deployments/${d.id}`}
        className="flex flex-wrap items-center justify-between gap-3 p-4 hover:bg-muted/40"
      >
        <span className="min-w-0 space-y-1">
          <span className="flex flex-wrap items-center gap-2">
            <span className="text-sm font-medium">
              {KIND[d.kind]} of <span className="font-mono">{shortSha(d.commit_sha)}</span>
            </span>
            {showEnvironment ? <EnvironmentBadge name={d.environment.name} size={d.environment.size} /> : null}
            <DeploymentBadge status={d.status} moving={!d.terminal} />
          </span>
          {d.error_message ? (
            <span className="block max-w-prose truncate text-xs text-muted-foreground">{d.error_message}</span>
          ) : null}
        </span>
        <span className="flex shrink-0 gap-4 text-xs text-muted-foreground">
          {d.monthly_cost_usd !== null ? <span>{formatUsd(d.monthly_cost_usd)} a month</span> : null}
          <span>{formatRelative(d.created_at)}</span>
        </span>
      </Link>
    </li>
  )
}

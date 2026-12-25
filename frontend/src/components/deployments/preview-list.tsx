'use client'

import Link from '@/components/app/link'
import { useState } from 'react'
import { ExternalLink } from 'lucide-react'
import { z } from 'zod'

import { ConfirmAction } from '@/components/app/confirm-action'
import { Money } from '@/components/app/money'
import { ErrorState } from '@/components/app/states'
import { StatusBadge } from '@/components/app/status-badge'
import { Time } from '@/components/app/time'
import { Button } from '@/components/ui/button'
import { apiFetch } from '@/lib/api/client'
import type { ApiFailure } from '@/lib/api/result'
import { PreviewSchema, type Preview } from '@/lib/api/schemas'
import { PREVIEW } from '@/lib/deployments/previews'

/** Longer, or not at all any more. */
export function PreviewActions({ environmentId, name, onChange }: { environmentId: string; name: string; onChange: () => void }) {
  const [busy, setBusy] = useState(false)
  const [failure, setFailure] = useState<ApiFailure | null>(null)

  async function keep() {
    setBusy(true)
    const answer = await apiFetch(`/environments/${environmentId}/keep`, PreviewSchema, { method: 'POST' })
    setBusy(false)
    setFailure(answer.ok ? null : answer)
    if (answer.ok) onChange()
  }
  async function end() {
    const answer = await apiFetch(`/environments/${environmentId}/end`, z.unknown(), { method: 'POST' })
    if (!answer.ok) return answer.message
    onChange()
  }

  return (
    <div className="space-y-2">
      <div className="flex flex-wrap gap-2">
        <Button variant="outline" size="sm" disabled={busy} onClick={() => void keep()}>
          Keep it longer<span className="sr-only"> ({name})</span>
        </Button>
        <ConfirmAction
          strength="ask"
          title={`Remove ${name}?`}
          consequences={<p>Everything in it is deleted, with its database. The next push to the pull request makes a new one.</p>}
          confirm="Remove it"
          working="Removing…"
          onConfirm={end}
        >
          <Button variant="outline" size="sm">
            Remove…<span className="sr-only"> {name}</span>
          </Button>
        </ConfirmAction>
      </div>
      {failure ? <ErrorState failure={failure} /> : null}
    </div>
  )
}

/** The copies that exist, one for each pull request. */
export function PreviewList({
  previews,
  projectId,
  canDeploy,
  onChange
}: {
  previews: Preview[]
  projectId: string
  canDeploy: boolean
  onChange: () => void
}) {
  return (
    <ul className="divide-y rounded-xl border">
      {previews.map((p) => (
        <li key={p.environment_id} className="flex flex-wrap items-start justify-between gap-x-6 gap-y-3 p-4">
          <div className="min-w-0 flex-1 basis-72 space-y-1">
            <p className="flex flex-wrap items-center gap-x-2 gap-y-1">
              <Link
                href={`/projects/${projectId}/environments/${p.environment_id}`}
                className="inline-flex min-h-6 items-center font-medium underline-offset-4 hover:underline"
              >
                {p.name}
              </Link>
              <StatusBadge {...PREVIEW[p.status]} />
            </p>
            <p className="text-sm">
              <a
                href={p.pull_request_url}
                target="_blank"
                rel="noreferrer"
                className="inline-flex min-h-6 max-w-full items-center gap-1.5 underline underline-offset-4"
              >
                <span dir="auto" className="truncate">
                  {p.pull_request.title}
                </span>
                <ExternalLink className="size-3.5 shrink-0" aria-hidden />
                <span className="sr-only">at its repository</span>
              </a>
            </p>
            {p.reason ? <p className="text-sm text-muted-foreground">{p.reason}</p> : null}
            <p className="flex flex-wrap items-center gap-x-3 text-xs text-muted-foreground">
              <span>Copy of {p.copy_of}</span>
              {p.status === 'ending' ? null : (
                <span>
                  goes away <Time at={p.expires_at} show="exact" />
                </span>
              )}
              {typeof p.monthly_usd === 'number' ? (
                <span>
                  <Money usd={p.monthly_usd / 30} /> a day
                </span>
              ) : null}
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            {p.url && p.status !== 'ending' ? (
              <Button asChild size="sm" variant="outline">
                <a href={p.url} target="_blank" rel="noreferrer">
                  Open<span className="sr-only"> {p.name}</span> <ExternalLink aria-hidden />
                </a>
              </Button>
            ) : null}
            {canDeploy && p.status !== 'ending' ? (
              <PreviewActions environmentId={p.environment_id} name={p.name} onChange={onChange} />
            ) : null}
          </div>
        </li>
      ))}
    </ul>
  )
}

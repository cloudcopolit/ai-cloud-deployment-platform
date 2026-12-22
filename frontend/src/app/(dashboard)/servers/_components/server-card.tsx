'use client'

import Link from 'next/link'
import { useRouter } from 'next/navigation'
import { useCallback, useId, useState } from 'react'
import { Server as ServerIcon, TriangleAlert } from 'lucide-react'
import { z } from 'zod'

import { ErrorState } from '@/components/app/states'
import { StatusBadge } from '@/components/deployments/badges'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { apiFetch } from '@/lib/api/client'
import type { ApiFailure } from '@/lib/api/result'
import { InstallCommandSchema, ServerSchema, type InstallCommand, type Server } from '@/lib/api/schemas'
import { formatRelative } from '@/lib/format'
import { usePoll } from '@/lib/use-poll'
import { CommandToRun } from './command-to-run'

function state(server: Server): { label: string; tone: 'ok' | 'info' | 'bad' } {
  if (server.status === 'PENDING') return { label: 'Waiting for the command', tone: 'info' }
  return server.online ? { label: 'Online', tone: 'ok' } : { label: 'Not heard of', tone: 'bad' }
}

function Facts({ server }: { server: Server }) {
  const f = server.facts
  if (!f) return null
  const rows = [
    ['Address', `${server.address ?? 'unknown'}${server.public ? '' : ' (not reachable from the internet)'}`],
    ['System', `${f.os_name}, ${f.arch}`],
    ['Size', `${f.cpus} CPU${f.cpus === 1 ? '' : 's'}, ${(f.memory_mb / 1024).toFixed(1)} GB memory`],
    ['Disk', `${f.disk_free_gb.toFixed(0)} of ${f.disk_total_gb.toFixed(0)} GB free`],
    ['Docker', f.docker || 'will be installed with the first deployment']
  ]
  return (
    <dl className="grid grid-cols-[5.5rem_1fr] gap-x-3 gap-y-1 text-sm">
      {rows.map(([name, value]) => (
        <div key={name} className="contents">
          <dt className="text-muted-foreground">{name}</dt>
          <dd className="min-w-0 break-words">{value}</dd>
        </div>
      ))}
    </dl>
  )
}

export function ServerCard({ initial, canAdmin }: { initial: Server; canAdmin: boolean }) {
  const router = useRouter()
  const id = useId()
  const [server, setServer] = useState(initial)
  const [command, setCommand] = useState<InstallCommand | null>(null)
  const [address, setAddress] = useState(initial.address ?? '')
  const [asking, setAsking] = useState(false)
  const [busy, setBusy] = useState(false)
  const [failure, setFailure] = useState<ApiFailure | null>(null)
  const path = `/servers/${server.id}`
  const { label, tone } = state(server)

  const refresh = useCallback(
    async (signal: AbortSignal) => {
      const latest = await apiFetch(path, ServerSchema, { signal })
      const changed = latest.ok && JSON.stringify(latest.data) !== JSON.stringify(server)
      if (changed) {
        setServer(latest.data)
        if (latest.data.status === 'ACTIVE') setCommand(null)
      }
      return { done: false, changed }
    },
    [path, server]
  )
  usePoll(refresh, { enabled: true, intervalMs: server.status === 'PENDING' ? 3000 : 10_000, maxMs: 30_000 })

  async function act<T>(method: 'POST' | 'PATCH' | 'DELETE', to: string, schema: z.ZodType<T>, body?: unknown) {
    setBusy(true)
    setFailure(null)
    const result = await apiFetch(to, schema, { method, body })
    setBusy(false)
    if (!result.ok) setFailure(result)
    return result.ok ? result.data : null
  }

  return (
    <li className="space-y-4 rounded-2xl border bg-card p-4 sm:p-5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="flex min-w-0 items-center gap-2 font-medium">
          <ServerIcon className="size-4 shrink-0 text-muted-foreground" aria-hidden />
          <span className="truncate">{server.name}</span>
        </h3>
        <span role="status">
          <StatusBadge label={label} tone={tone} />
        </span>
      </div>
      {server.status === 'ACTIVE' && !server.online && server.last_seen_at ? (
        <p className="text-sm">
          Last heard of {formatRelative(server.last_seen_at)}. What runs there goes on running. On the server,{' '}
          <code className="text-xs">systemctl status cloudpilot-agent</code> says more.
        </p>
      ) : null}
      <Facts server={server} />
      {server.problems.length ? (
        <ul className="space-y-1 text-sm">
          {server.problems.map((problem) => (
            <li key={problem} className="flex items-start gap-2">
              <TriangleAlert className="mt-0.5 size-4 shrink-0 text-warning" aria-hidden /> {problem}
            </li>
          ))}
        </ul>
      ) : null}
      {server.environments.length ? (
        <p className="text-sm">
          <span className="text-muted-foreground">Runs </span>
          {server.environments.map((e, i) => (
            <span key={e.id}>
              {i ? ', ' : ''}
              <Link href={`/projects/${e.project_id}/environments/${e.id}`} className="underline underline-offset-4">
                {e.project_name} / {e.name}
              </Link>
            </span>
          ))}
        </p>
      ) : null}
      {command ? <CommandToRun made={command} /> : null}
      {failure ? <ErrorState failure={failure} /> : null}
      {canAdmin ? (
        <details className="text-sm">
          <summary className="cursor-pointer text-muted-foreground">Change or remove</summary>
          <div className="mt-3 space-y-4">
            <form
              className="flex flex-wrap items-end gap-2"
              onSubmit={(event) => {
                event.preventDefault()
                void act('PATCH', path, ServerSchema, { address: address.trim() || null }).then(
                  (changed) => changed && setServer(changed)
                )
              }}
            >
              <div className="min-w-48 flex-1 space-y-1.5">
                <Label htmlFor={`${id}-address`}>Public IP address</Label>
                <Input
                  id={`${id}-address`}
                  className="font-mono"
                  value={address}
                  placeholder="The address its calls come from"
                  onChange={(event) => setAddress(event.target.value)}
                />
              </div>
              <Button type="submit" variant="outline" size="lg" disabled={busy}>
                Save
              </Button>
            </form>
            <div className="flex flex-wrap items-center gap-2">
              <Button
                type="button"
                variant="outline"
                size="sm"
                disabled={busy}
                onClick={() => void act('POST', `${path}/install-command`, InstallCommandSchema).then(setCommand)}
              >
                New install command
              </Button>
              {asking ? (
                <>
                  <span>Its access ends now; applications go on running. Remove?</span>
                  <Button
                    type="button"
                    variant="destructive"
                    size="sm"
                    disabled={busy}
                    onClick={() => void act('DELETE', path, z.unknown()).then((ok) => ok !== null && router.refresh())}
                  >
                    Yes
                  </Button>
                  <Button type="button" variant="outline" size="sm" onClick={() => setAsking(false)}>
                    No
                  </Button>
                </>
              ) : (
                <Button type="button" variant="outline" size="sm" onClick={() => setAsking(true)}>
                  Remove server
                </Button>
              )}
            </div>
          </div>
        </details>
      ) : null}
    </li>
  )
}

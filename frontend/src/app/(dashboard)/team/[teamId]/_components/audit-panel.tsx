import { useId, useState } from 'react'
import { Download, ShieldAlert, ShieldCheck } from 'lucide-react'

import { ErrorState } from '@/components/app/states'
import { Panel } from '@/components/deployments/panel'
import { Button } from '@/components/ui/button'
import { Label } from '@/components/ui/label'
import { Select } from '@/components/ui/select'
import { apiFetch } from '@/lib/api/client'
import type { ApiFailure } from '@/lib/api/result'
import {
  AuditPageSchema,
  AuditVerificationSchema,
  type AuditPage,
  type AuditVerification,
  type TeamAuditEntry,
  type TeamMember
} from '@/lib/api/schemas'
import { actionText, detailText } from '@/lib/audit'

const API_URL = process.env.NEXT_PUBLIC_API_URL ?? 'http://localhost:8000'

function Entry({ entry }: { entry: TeamAuditEntry }) {
  const details = detailText(entry.details)
  return (
    <li className="grid gap-x-4 gap-y-0.5 py-2.5 text-sm sm:grid-cols-[11rem_1fr]">
      <time dateTime={entry.created_at} className="font-mono text-xs text-muted-foreground sm:pt-0.5">
        {new Date(entry.created_at).toLocaleString()}
      </time>
      <div className="min-w-0">
        <p>
          <span className="font-medium">{entry.actor_name ?? 'CloudPilot'}</span> · {actionText(entry.action)}
          {entry.target_name && entry.target_name !== entry.actor_name ? `: ${entry.target_name}` : null}
        </p>
        {details ? <p className="text-xs break-words text-muted-foreground">{details}</p> : null}
      </div>
    </li>
  )
}

function Verification({ teamId }: { teamId: string }) {
  const [result, setResult] = useState<AuditVerification | null>(null)
  const [failure, setFailure] = useState<ApiFailure | null>(null)
  const [busy, setBusy] = useState(false)

  async function verify() {
    setBusy(true)
    const answer = await apiFetch(`/teams/${teamId}/audit/verification`, AuditVerificationSchema)
    setBusy(false)
    if (answer.ok) setResult(answer.data)
    else setFailure(answer)
  }

  return (
    <div className="space-y-2">
      <Button type="button" variant="outline" size="sm" disabled={busy} onClick={() => void verify()}>
        {busy ? 'Checking…' : 'Check that nobody changed it'}
      </Button>
      <div role="status" className="text-sm">
        {result?.intact ? (
          <p className="flex items-center gap-1.5 text-success">
            <ShieldCheck className="size-4" aria-hidden /> All {result.entries} entries are as they were written.
          </p>
        ) : result ? (
          <p className="flex items-center gap-1.5 text-destructive">
            <ShieldAlert className="size-4" aria-hidden /> Entry {result.broken_entry_id} was changed, or one before it is
            missing.
          </p>
        ) : null}
      </div>
      {failure ? <ErrorState failure={failure} /> : null}
    </div>
  )
}

/** Who did what in this team, newest first. */
export function AuditPanel({
  teamId,
  members,
  actions,
  initial
}: {
  teamId: string
  members: TeamMember[]
  actions: string[]
  initial: AuditPage
}) {
  const id = useId()
  const [page, setPage] = useState(initial)
  const [actor, setActor] = useState('')
  const [action, setAction] = useState('')
  const [busy, setBusy] = useState(false)
  const [failure, setFailure] = useState<ApiFailure | null>(null)

  const query = (who: string, what: string, before?: string) =>
    new URLSearchParams({
      ...(who ? { actor_id: who } : {}),
      ...(what ? { action: what } : {}),
      ...(before ? { before } : {})
    }).toString()

  async function load(who: string, what: string, before?: string) {
    setBusy(true)
    setFailure(null)
    const result = await apiFetch(`/teams/${teamId}/audit?${query(who, what, before)}`, AuditPageSchema)
    setBusy(false)
    if (!result.ok) return setFailure(result)
    setPage((old) => (before ? { ...result.data, entries: [...old.entries, ...result.data.entries] } : result.data))
  }

  return (
    <Panel
      title="Audit log"
      description="Every entry holds the hash of the one before it, so a change or a gap shows. Entries cannot be edited or deleted."
      actions={
        <div className="flex gap-2">
          {(['csv', 'jsonl'] as const).map((format) => (
            <Button key={format} asChild variant="outline" size="sm">
              <a href={`${API_URL}/teams/${teamId}/audit/export?format=${format}&${query(actor, action)}`}>
                <Download aria-hidden /> {format === 'csv' ? 'CSV' : 'JSON'}
              </a>
            </Button>
          ))}
        </div>
      }
    >
      <div className="grid gap-3 sm:grid-cols-2 lg:max-w-xl">
        <div className="space-y-1.5">
          <Label htmlFor={`${id}-actor`}>Who</Label>
          <Select
            id={`${id}-actor`}
            value={actor}
            onChange={(event) => {
              setActor(event.target.value)
              void load(event.target.value, action)
            }}
          >
            <option value="">Everybody</option>
            {members.map((m) => (
              <option key={m.user_id} value={m.user_id}>
                {m.name ?? m.email}
              </option>
            ))}
          </Select>
        </div>
        <div className="space-y-1.5">
          <Label htmlFor={`${id}-action`}>What</Label>
          <Select
            id={`${id}-action`}
            value={action}
            onChange={(event) => {
              setAction(event.target.value)
              void load(actor, event.target.value)
            }}
          >
            <option value="">Everything</option>
            {actions.map((name) => (
              <option key={name} value={name}>
                {actionText(name)}
              </option>
            ))}
          </Select>
        </div>
      </div>
      {failure ? <ErrorState failure={failure} /> : null}
      {page.entries.length ? (
        <ul className="divide-y" aria-busy={busy}>
          {page.entries.map((entry) => (
            <Entry key={entry.id} entry={entry} />
          ))}
        </ul>
      ) : (
        <p className="text-sm text-muted-foreground">Nothing here yet.</p>
      )}
      <div className="flex flex-wrap items-start justify-between gap-3">
        <Verification teamId={teamId} />
        {page.next ? (
          <Button
            type="button"
            variant="outline"
            size="sm"
            disabled={busy}
            onClick={() => void load(actor, action, page.next ?? undefined)}
          >
            Older entries
          </Button>
        ) : null}
      </div>
    </Panel>
  )
}

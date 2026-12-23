import { useState } from 'react'
import { Download, ShieldAlert, ShieldCheck } from 'lucide-react'

import { DataTable, type Column } from '@/components/app/data-table'
import { Field } from '@/components/app/field'
import { Person } from '@/components/app/person'
import { ErrorState } from '@/components/app/states'
import { Time } from '@/components/app/time'
import { Panel } from '@/components/deployments/panel'
import { Button } from '@/components/ui/button'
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

const columns = (myId: string): Column<TeamAuditEntry>[] => [
  {
    id: 'what',
    header: 'What',
    lead: true,
    cell: (entry) => {
      const details = detailText(entry.details)
      return (
        <>
          <span className="block font-medium break-words">
            {actionText(entry.action)}
            {entry.target_name && entry.target_name !== entry.actor_name ? `: ${entry.target_name}` : null}
          </span>
          {details ? <span className="block max-w-prose text-xs wrap-anywhere text-muted-foreground">{details}</span> : null}
        </>
      )
    }
  },
  {
    id: 'who',
    header: 'Who',
    cell: (entry) => (
      <Person
        actor={{
          kind: entry.actor_token ? 'token' : entry.actor_user_id ? 'person' : 'cloudpilot',
          name: entry.actor_name,
          token: entry.actor_token,
          you: entry.actor_user_id === myId
        }}
      />
    )
  },
  { id: 'when', header: 'When', cell: (entry) => <Time at={entry.created_at} show="exact" /> },
  {
    id: 'from',
    header: 'From',
    cell: (entry) => <span className="font-mono text-xs text-muted-foreground">{entry.ip ?? '—'}</span>
  }
]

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
  myId,
  members,
  actions,
  initial
}: {
  teamId: string
  myId: string
  members: TeamMember[]
  actions: string[]
  initial: AuditPage
}) {
  // until somebody asks for others, the newest: a change on this page brings them after it opened
  const [asked, setPage] = useState<AuditPage | null>(null)
  const page = asked ?? initial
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
    setPage(before ? { ...result.data, entries: [...page.entries, ...result.data.entries] } : result.data)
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
        <Field label="Who">
          {(control) => (
            <Select
              {...control}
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
          )}
        </Field>
        <Field label="What">
          {(control) => (
            <Select
              {...control}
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
          )}
        </Field>
      </div>
      {failure ? <ErrorState failure={failure} /> : null}
      <div aria-busy={busy}>
        <DataTable
          caption="Entries of the audit log"
          rows={page.entries}
          rowKey={(entry) => entry.id}
          empty={<p className="text-sm text-muted-foreground">No entry matches.</p>}
          columns={columns(myId)}
        />
      </div>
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

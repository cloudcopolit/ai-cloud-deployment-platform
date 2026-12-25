import Link from '@/components/app/link'
import { useState } from 'react'

import { DataTable } from '@/components/app/data-table'
import { Field } from '@/components/app/field'
import { Section } from '@/components/app/section'
import { EmptyState, ErrorState } from '@/components/app/states'
import { CostsByMonth } from '@/components/charts/costs-by-month'
import { Panel } from '@/components/deployments/panel'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Select } from '@/components/ui/select'
import { ClientSchema, type Client, type Team } from '@/lib/api/schemas'
import { formatUsd } from '@/lib/format'
import { may } from '@/lib/permissions'
import { LANGUAGES, type Language } from '@/lib/text/language'
import { useChange } from './use-change'

/** For a team that works for others: each client with what belongs to it. */
export function ClientsPanel({ team, clients }: { team: Team; clients: Client[] }) {
  const changes = may(team, 'environments')
  // the same people who see what the team pays
  const paid = may(team, 'billing') || may(team, 'connections') || team.role === 'ADMIN'
  return (
    <div className="space-y-6">
      <Section id="clients" title="Clients">
        <DataTable
          caption="Clients of this team"
          rows={clients}
          rowKey={(c) => c.id}
          sort={{ id: 'name' }}
          empty={
            <EmptyState title="No clients">
              Name those you work for, and their projects, AWS accounts, servers and people no longer mix. A team that works for
              itself needs none.
            </EmptyState>
          }
          columns={[
            {
              id: 'name',
              header: 'Client',
              lead: true,
              by: (c) => c.name.toLowerCase(),
              cell: (c) => (
                <Link href={`/team/${team.id}/clients/${c.id}`} className="font-medium underline-offset-4 hover:underline">
                  <bdi>{c.name}</bdi>
                </Link>
              )
            },
            { id: 'projects', header: 'Projects', by: (c) => c.projects.length, cell: (c) => c.projects.length },
            { id: 'running', header: 'Running', by: (c) => c.running, cell: (c) => c.running },
            {
              id: 'alerts',
              header: 'Problems',
              by: (c) => c.open_alerts,
              cell: (c) => (c.open_alerts ? <span className="font-medium text-destructive">{c.open_alerts}</span> : 'None')
            },
            {
              id: 'aws',
              header: 'AWS this month',
              align: 'end',
              by: (c) => c.aws_usd,
              cell: (c) => <span className="tabular-nums">{formatUsd(c.aws_usd)}</span>
            },
            {
              id: 'report',
              header: 'Report',
              align: 'end',
              cell: (c) => (
                <Button asChild variant="outline" size="sm">
                  <Link href={`/team/${team.id}/clients/${c.id}/report`}>
                    Report<span className="sr-only"> for {c.name}</span>
                  </Link>
                </Button>
              )
            }
          ]}
        />
      </Section>
      {clients.length && paid ? <CostsByMonth path={`/teams/${team.id}`} by="client" /> : null}
      {changes ? <AddClient team={team} /> : null}
    </div>
  )
}

function AddClient({ team }: { team: Team }) {
  const [name, setName] = useState('')
  const [language, setLanguage] = useState<Language>('en')
  const { busy, failure, change } = useChange()

  async function add(event: React.FormEvent) {
    event.preventDefault()
    const made = await change('POST', `/teams/${team.id}/clients`, ClientSchema, { name, report_language: language })
    if (made) setName('')
  }

  return (
    <Panel title="Add a client" description="Nothing changes for your projects until you give them to the client.">
      <form onSubmit={(event) => void add(event)} className="flex flex-wrap items-end gap-3">
        <Field label="Name of the client" className="min-w-56 flex-1">
          {(control) => (
            <Input
              {...control}
              required
              maxLength={120}
              autoComplete="off"
              value={name}
              onChange={(event) => setName(event.target.value)}
            />
          )}
        </Field>
        <Field label="Language of its reports" className="w-48">
          {(control) => (
            <Select {...control} value={language} onChange={(event) => setLanguage(event.target.value as Language)}>
              {(Object.keys(LANGUAGES) as Language[]).map((one) => (
                <option key={one} value={one} lang={one}>
                  {LANGUAGES[one].name}
                </option>
              ))}
            </Select>
          )}
        </Field>
        <Button type="submit" disabled={busy}>
          Add the client
        </Button>
      </form>
      {failure ? <ErrorState failure={failure} /> : null}
    </Panel>
  )
}

import Link from 'next/link'

import { Field } from '@/components/app/field'
import { PageHeader } from '@/components/app/page-header'
import { ErrorState, Notice } from '@/components/app/states'
import { StatusBadge } from '@/components/app/status-badge'
import { Input } from '@/components/ui/input'
import { formatUsd } from '@/lib/format'
import { Action } from '~/components/action'
import { Back } from '~/components/back'
import { Cell, Figure, Figures, Section, Table } from '~/components/table'
import { Time } from '~/components/time'
import { Visit } from '~/components/visit'
import { WorkTable } from '~/components/work-table'
import { get, getMe, type Schemas } from '~/lib/api'
import { count, LIMITS, words } from '~/lib/text'

export const metadata = { title: 'Customer' }

const KIND = { aws: 'AWS account', server: 'Server', repository: 'Repository' } as const

export default async function CustomerPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params
  const [found, me] = await Promise.all([get<Schemas['CustomerRead']>(`/customers/${encodeURIComponent(id)}`), getMe()])
  if (!found.ok) return <ErrorState failure={found} />
  const team = found.data
  const may = (permission: string) => me.ok && me.data.permissions.includes(permission)
  return (
    <>
      <Back href="/customers">Customers</Back>
      <PageHeader
        title={team.name}
        description={
          <>
            {team.plan ?? 'No plan'} · customer since <Time at={team.created_at} /> ·{' '}
            <span className="font-mono text-xs">{team.id}</span>
          </>
        }
        actions={
          <>
            {may('work') && team.support_until ? <Visit teamId={team.id} name={team.name} /> : null}
            {may('pause') ? <PauseOrResume team={team} /> : null}
          </>
        }
      />
      {team.paused_at ? (
        <Notice tone="warning" title="New work of this team is paused">
          {team.paused_reason} · since <Time at={team.paused_at} />. What runs keeps running, and they can remove it.
        </Notice>
      ) : null}
      {team.support_until ? (
        <Notice title="They let us look at their pages">
          Until <Time at={team.support_until} show="exact" />, half an hour at a time.
        </Notice>
      ) : null}
      <Figures label="Numbers">
        <Figure name="Live environments" value={team.environments.filter((e) => e.monthly_usd !== null).length} />
        <Figure
          name="AWS, as estimated"
          value={formatUsd(team.environments.reduce((sum, e) => sum + (e.monthly_usd ?? 0), 0))}
          note="a month, for what is live"
        />
        <Figure name="Language models" value={formatUsd(team.ai_usd_30_days)} note="in 30 days, where a price is known" />
        <Figure name="Calls to models" value={count.format(team.ai_calls_30_days)} note="in 30 days" />
      </Figures>
      {may('billing') ? (
        <p>
          <Link href={`/customers/${team.id}/billing`} className="underline underline-offset-4">
            Invoices, payments and credit of this team
          </Link>
        </p>
      ) : null}
      <Section title="What failed lately">
        <WorkTable rows={team.failures} label="What failed lately" empty="Nothing failed." team={false} />
      </Section>
      <Section title="Environments">
        <Table label="Environments" head={['Environment', 'Place', 'Last deployment', '#A month']} empty="None yet.">
          {team.environments.map((e) => (
            <tr key={e.id}>
              <Cell>
                <span className="font-medium">{e.name}</span> <span className="text-muted-foreground">{e.project}</span>
              </Cell>
              <Cell>{e.place ?? 'Not chosen'}</Cell>
              <Cell>{e.status ? words(e.status) : 'Nothing was deployed'}</Cell>
              <Cell number>{e.monthly_usd === null ? '—' : formatUsd(e.monthly_usd)}</Cell>
            </tr>
          ))}
        </Table>
      </Section>
      <Section title="Connections">
        <Table label="Connections" head={['Kind', 'Name', 'State', 'Last seen']} empty="Nothing is connected.">
          {team.connections.map((c) => (
            <tr key={`${c.kind}-${c.name}`}>
              <Cell>{KIND[c.kind]}</Cell>
              <Cell className="font-medium">{c.name}</Cell>
              <Cell>{words(c.status)}</Cell>
              <Cell>{c.kind === 'repository' ? '—' : <Time at={c.seen_at} />}</Cell>
            </tr>
          ))}
        </Table>
      </Section>
      <div className="grid gap-8 xl:grid-cols-2">
        <Section title="People">
          <Table label="People" head={['Name', 'Email', 'GitHub', 'Role']} empty="Nobody is in this team.">
            {team.members.map((person) => (
              <tr key={`${person.email}-${person.github_login}-${person.name}`}>
                <Cell className="font-medium">{person.name ?? '—'}</Cell>
                <Cell>{person.email ?? '—'}</Cell>
                <Cell>{person.github_login ?? '—'}</Cell>
                <Cell>{words(person.role)}</Cell>
              </tr>
            ))}
          </Table>
        </Section>
        <Section title="Limits">
          <Table label="Limits" head={['Limit', '#Used', '#Allowed', '']} empty="This plan has no limits.">
            {team.limits.map((limit) => (
              <tr key={limit.key}>
                <Cell className="font-medium">
                  {LIMITS[limit.key] ?? words(limit.key)}
                  {limit.until ? (
                    <div className="text-xs font-normal text-muted-foreground">
                      The plan has {limit.plan}. Changed until <Time at={limit.until} />
                    </div>
                  ) : null}
                </Cell>
                <Cell number>{limit.used}</Cell>
                <Cell number>
                  {limit.override ?? limit.plan ?? 'Any'} {limit.until ? <StatusBadge tone="info" label="Changed" /> : null}
                </Cell>
                <Cell>{may('limits') ? <LimitActions teamId={team.id} limit={limit} /> : null}</Cell>
              </tr>
            ))}
          </Table>
        </Section>
      </div>
    </>
  )
}

function PauseOrResume({ team }: { team: Schemas['CustomerRead'] }) {
  if (team.paused_at) {
    return (
      <Action
        label="Resume"
        title={`Let ${team.name} work again`}
        explain="They can analyze and deploy again at once."
        path={`/customers/${team.id}/resume`}
        seenBy="customer"
      />
    )
  }
  return (
    <Action
      label="Pause new work"
      title={`Pause new work of ${team.name}`}
      explain={
        'They cannot analyze, deploy or connect anything. What runs keeps running, and they can still remove it.' +
        (team.paying ? ' This team pays, so a second person has to agree.' : '')
      }
      path={`/customers/${team.id}/pause`}
      seenBy="customer"
      tone="destructive"
    />
  )
}

function LimitActions({ teamId, limit }: { teamId: string; limit: Schemas['CustomerLimit'] }) {
  const name = LIMITS[limit.key] ?? limit.key
  return (
    <div className="flex justify-end gap-2">
      <Action
        label="Change"
        title={`${name}: another limit for a while`}
        explain="After these days the limit of the plan counts again."
        path={`/customers/${teamId}/limits`}
        body={{ key: limit.key }}
        numbers={['value', 'days']}
        seenBy="customer"
        fields={
          <div className="grid grid-cols-2 gap-3">
            <Field label="Allowed">
              {(control) => (
                <Input
                  {...control}
                  name="value"
                  type="number"
                  min={0}
                  max={100000}
                  required
                  defaultValue={limit.override ?? limit.plan ?? 1}
                />
              )}
            </Field>
            <Field label="For how many days">
              {(control) => <Input {...control} name="days" type="number" min={1} max={365} required defaultValue={30} />}
            </Field>
          </div>
        }
      />
      {limit.until ? (
        <Action
          label="End"
          title={`${name}: back to the plan’s limit`}
          explain="What they have stays; they cannot add more than the plan allows."
          path={`/customers/${teamId}/limits/${limit.key}/end`}
          seenBy="customer"
        />
      ) : null}
    </div>
  )
}

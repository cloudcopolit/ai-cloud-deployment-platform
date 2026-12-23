import Link from 'next/link'

import { PageHeader } from '@/components/app/page-header'
import { ErrorState, Notice } from '@/components/app/states'
import { JobBadge } from '@/components/app/status-badge'
import { formatDuration } from '@/lib/format'
import { Action } from '~/components/action'
import { Back } from '~/components/back'
import { Cell, Section, Table } from '~/components/table'
import { Time } from '~/components/time'
import { WorkStatus } from '~/components/work-status'
import { get, getMe, type Schemas } from '~/lib/api'
import { words } from '~/lib/text'

export const metadata = { title: 'Work' }

function lasted(from: string | null, to: string | null): string {
  return from && to ? formatDuration(new Date(to).getTime() - new Date(from).getTime()) : '—'
}

export default async function WorkItemPage({ params }: { params: Promise<{ kind: string; id: string }> }) {
  const { kind, id } = await params
  const [found, me] = await Promise.all([
    get<Schemas['WorkRead']>(`/work/${encodeURIComponent(kind)}/${encodeURIComponent(id)}`),
    getMe()
  ])
  if (!found.ok) return <ErrorState failure={found} />
  const { work, steps, plan } = found.data
  const mayAct = me.ok && me.data.permissions.includes('work.act')
  const title = `${words(work.kind)} of ${work.commit.slice(0, 7)}`
  const facts: [string, React.ReactNode][] = [
    [
      'Customer',
      <Link key="c" href={`/customers/${work.team_id}`} prefetch={false} className="underline">
        {work.team}
      </Link>
    ],
    ['Project', work.project],
    ['Repository', found.data.repository],
    ['Environment', work.environment],
    ['Place', found.data.place],
    ['Asked for by', found.data.asked_by ?? 'A rule of the environment'],
    ['Asked for', <Time key="a" at={work.created_at} />],
    ['Took', lasted(work.started_at, work.completed_at)],
    ['Tries', work.attempts],
    ['Process', work.process],
    ['Plan', plan ? `${plan.add ?? 0} to add, ${plan.change ?? 0} to change, ${plan.destroy ?? 0} to remove` : null],
    ['In their CloudTrail', found.data.sessions.length ? found.data.sessions.join(', ') : null]
  ]
  return (
    <>
      <Back href="/work">Work</Back>
      <PageHeader
        title={title}
        description={<WorkStatus work={work} />}
        actions={
          mayAct ? (
            <>
              {work.can_stop ? (
                <Action
                  label="Stop"
                  title="Stop this work"
                  explain="Nothing changed at the customer yet, and nothing will. The process that has it ends it within seconds."
                  path={`/work/${work.kind}/${work.id}/stop`}
                  seenBy="customer"
                  tone="destructive"
                />
              ) : null}
              {work.can_retry ? (
                <Action
                  label="Try again"
                  title={work.kind === 'deployment' ? 'Make the plan again' : 'Analyze again'}
                  explain={
                    work.kind === 'deployment'
                      ? 'The same commit, design and environment. The customer reads and approves the new plan; nothing changes before that.'
                      : 'The same commit with the same answers.'
                  }
                  path={`/work/${work.kind}/${work.id}/retry`}
                  seenBy="customer"
                  done="Asked for. It starts in a moment."
                />
              ) : null}
            </>
          ) : null
        }
      />
      {work.error ? (
        <Notice tone="warning" title={work.error_code ?? 'What happened'}>
          {work.error}
        </Notice>
      ) : null}
      <dl className="grid gap-x-8 gap-y-3 rounded-xl border bg-card p-4 text-sm sm:grid-cols-2 lg:grid-cols-3">
        {facts
          .filter(([, value]) => value !== null && value !== undefined)
          .map(([name, value]) => (
            <div key={name} className="min-w-0">
              <dt className="text-muted-foreground">{name}</dt>
              <dd className="mt-0.5 break-words">{value}</dd>
            </div>
          ))}
      </dl>
      <Section title={work.kind === 'delivery' ? 'Checks of the repository' : 'Steps'}>
        <Table label="Steps" head={['Step', 'State', '#Took', 'What happened']} empty="It has not started.">
          {steps.map((step, index) => (
            <tr key={`${step.name}-${index}`}>
              <Cell className="font-medium">{words(step.name)}</Cell>
              <Cell>
                <JobBadge status={step.status} />
              </Cell>
              <Cell number>{lasted(step.started_at, step.completed_at)}</Cell>
              <Cell className="max-w-xl min-w-48">
                {step.error ?? '—'}
                {step.error_code ? <div className="font-mono text-xs text-muted-foreground">{step.error_code}</div> : null}
              </Cell>
            </tr>
          ))}
        </Table>
      </Section>
    </>
  )
}

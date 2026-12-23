import type { Metadata } from 'next'

import { Notice } from '@/components/app/states'
import { StatusBadge } from '@/components/app/status-badge'
import { Time } from '@/components/app/time'
import { PublicPage } from '@/components/public/frame'
import { StatusSchema, type Announcement, type Status, type StatusPart } from '@/lib/api/schemas'
import { askApi } from '@/lib/api/server'
import type { Tone } from '@/lib/deployments/status'
import { KeepFresh } from './keep-fresh'

export const metadata: Metadata = {
  title: 'Status',
  description: 'Whether each part of CloudPilot works now, what is planned, and what happened in the last 90 days.',
  alternates: { canonical: '/status' }
}
export const dynamic = 'force-dynamic'

const STATE: Record<StatusPart['state'], { label: string; tone: Tone }> = {
  ok: { label: 'Works', tone: 'ok' },
  paused: { label: 'Paused by us', tone: 'warn' },
  silent: { label: 'Does not answer', tone: 'bad' }
}

/** A part that answers can still do its work badly: then what we announced counts. */
function stateOf(part: StatusPart, now: Announcement[]): { label: string; tone: Tone } {
  const about = now.filter((one) => one.parts.includes(part.key))
  if (part.state !== 'ok' || !about.length) return STATE[part.state]
  return about.some((one) => one.kind === 'INCIDENT')
    ? { label: 'Has a problem', tone: 'warn' }
    : { label: 'Maintenance', tone: 'info' }
}

/** One sentence that is true for all parts together. */
function inShort(status: Status): string {
  if (status.now.some((one) => one.kind === 'INCIDENT')) return 'Something is wrong, and we work on it'
  if (status.parts.some((part) => part.state === 'silent')) return 'A part of CloudPilot does not answer'
  if (status.now.length) return 'We are doing maintenance'
  if (status.parts.some((part) => part.state === 'paused')) return 'A part of CloudPilot is paused'
  return 'Every part works'
}

export default async function StatusPage() {
  const answer = await askApi('/status', StatusSchema, undefined, 5_000)
  const status = answer.ok ? answer.data : null
  const names = new Map(status?.parts.map((part) => [part.key, part.name]))
  return (
    <PublicPage>
      <KeepFresh />
      <div className="mx-auto max-w-3xl space-y-12 pt-4">
        <header className="space-y-3">
          <p className="text-sm text-muted-foreground">CloudPilot status</p>
          <h1 className="font-brand text-5xl leading-none font-semibold text-balance">
            {status ? inShort(status) : 'CloudPilot does not answer right now'}
          </h1>
          <p className="text-lg text-muted-foreground">
            Your applications run in your own AWS account or on your own server. They go on when CloudPilot does not.
          </p>
          {status ? (
            <p className="text-sm text-muted-foreground">
              Read <Time at={status.at} show="exact" />
            </p>
          ) : null}
        </header>
        {status ? (
          <>
            {status.now.length ? <Announcements title="Now" rows={status.now} names={names} /> : null}
            <section aria-labelledby="parts" className="space-y-3">
              <h2 id="parts" className="text-2xl font-semibold">
                Parts
              </h2>
              <ul className="divide-y border-y">
                {status.parts.map((part) => (
                  <li key={part.key} className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1 py-3">
                    <span className="font-medium">{part.name}</span>
                    <StatusBadge {...stateOf(part, status.now)} />
                    {part.note ? <p className="w-full text-sm text-muted-foreground">{part.note}</p> : null}
                  </li>
                ))}
              </ul>
            </section>
            {status.planned.length ? <Announcements title="Planned" rows={status.planned} names={names} /> : null}
            <Announcements title="The last 90 days" rows={status.past} names={names} empty="Nothing was reported." />
          </>
        ) : (
          <Notice tone="warning" title="This page could not ask the other parts">
            So we cannot tell you what is wrong yet. Plans, approvals and logs cannot be reached; what runs is not touched. This
            page asks again by itself.
          </Notice>
        )}
      </div>
    </PublicPage>
  )
}

function Announcements({
  title,
  rows,
  names,
  empty
}: {
  title: string
  rows: Announcement[]
  names: Map<string, string>
  empty?: string
}) {
  const id = title.toLowerCase().replaceAll(' ', '-')
  return (
    <section aria-labelledby={id} className="space-y-4">
      <h2 id={id} className="text-2xl font-semibold">
        {title}
      </h2>
      {rows.length ? null : <p className="text-muted-foreground">{empty}</p>}
      {rows.map((row) => (
        <article key={row.id} className="space-y-3 rounded-xl border bg-card p-4 sm:p-5">
          <div className="space-y-1">
            <h3 className="font-semibold">{row.title}</h3>
            <p className="text-sm text-muted-foreground">
              {row.kind === 'INCIDENT' ? 'Incident' : 'Maintenance'}, from <Time at={row.starts_at} show="exact" />
              {row.ends_at ? (
                <>
                  {' '}
                  until <Time at={row.ends_at} show="exact" />
                </>
              ) : null}
              {row.parts.length ? <>. {row.parts.map((key) => names.get(key) ?? key).join(', ')}</> : null}
            </p>
          </div>
          <ol className="space-y-2 text-sm">
            {row.said.toReversed().map((entry) => (
              <li key={entry.at} className="grid gap-x-4 sm:grid-cols-[11rem_minmax(0,1fr)]">
                <span className="text-muted-foreground">
                  <Time at={entry.at} show="exact" />
                </span>
                <p className="whitespace-pre-line">{entry.text}</p>
              </li>
            ))}
          </ol>
        </article>
      ))}
    </section>
  )
}

import { PageHeader } from '@/components/app/page-header'
import { EmptyState, ErrorState } from '@/components/app/states'
import { StatusBadge } from '@/components/app/status-badge'
import { Announce, SayMore } from '~/components/announce'
import { Time } from '~/components/time'
import { get, getMe, type Schemas } from '~/lib/api'

export const metadata = { title: 'Announcements' }

function stateOf(row: Schemas['AnnouncementRow'], now: number) {
  if (row.ends_at && Date.parse(row.ends_at) <= now) return { label: 'Over', tone: 'muted' as const }
  if (Date.parse(row.starts_at) > now) return { label: 'Planned', tone: 'info' as const }
  return { label: 'Now', tone: 'warn' as const }
}

export default async function AnnouncementsPage() {
  const [found, me] = await Promise.all([get<Schemas['AnnouncementList']>('/announcements'), getMe()])
  if (!found.ok) return <ErrorState failure={found} />
  const { parts, rows } = found.data
  const may = me.ok && me.data.permissions.includes('switches')
  const now = new Date().getTime()
  const nameOf = (key: string) => parts.find((part) => part.key === key)?.name ?? key
  return (
    <>
      <PageHeader
        title="Announcements"
        description="What all customers read on the status page, and on top of their pages while it goes on."
        actions={may ? <Announce parts={parts} /> : null}
      />
      {rows.length ? null : <EmptyState title="Nothing was announced yet" />}
      <ul className="space-y-3">
        {rows.map((row) => {
          const state = stateOf(row, now)
          return (
            <li key={row.id} className="flex flex-wrap items-start justify-between gap-4 rounded-xl border bg-card p-4">
              <div className="max-w-2xl min-w-0 space-y-2 text-sm">
                <h2 className="flex flex-wrap items-center gap-2 text-lg font-semibold">
                  {row.title} <StatusBadge {...state} />
                </h2>
                <p className="text-muted-foreground">
                  {row.kind === 'INCIDENT' ? 'Incident' : 'Maintenance'}, from <Time at={row.starts_at} show="exact" />
                  {row.ends_at ? (
                    <>
                      {' '}
                      until <Time at={row.ends_at} show="exact" />
                    </>
                  ) : null}
                  {row.parts.length ? `. ${row.parts.map(nameOf).join(', ')}` : ''}
                </p>
                <ol className="space-y-1">
                  {row.said.toReversed().map((entry) => (
                    <li key={entry.at}>
                      <span className="text-muted-foreground">
                        <Time at={entry.at} />:
                      </span>{' '}
                      {entry.text}
                    </li>
                  ))}
                </ol>
              </div>
              {may && state.label !== 'Over' ? <SayMore id={row.id} title={row.title} /> : null}
            </li>
          )
        })}
      </ul>
    </>
  )
}

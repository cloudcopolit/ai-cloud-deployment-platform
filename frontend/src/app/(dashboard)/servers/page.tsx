import { Suspense } from 'react'

import { PageHeader } from '@/components/app/page-header'
import { Section } from '@/components/app/section'
import { EmptyState, ErrorState } from '@/components/app/states'
import { Skeleton } from '@/components/ui/skeleton'
import { ServerSchema } from '@/lib/api/schemas'
import { apiGet } from '@/lib/api/server'
import { getTeams } from '@/lib/session'
import { clientNames } from '@/lib/clients'
import { may } from '@/lib/permissions'
import { AddServer } from './_components/add-server'
import { ServerCard } from './_components/server-card'

export const metadata = { title: 'Servers' }

export default function ServersPage() {
  return (
    <>
      <PageHeader
        title="Servers"
        description="Your own machines: a VPS, or a server in your building. A small agent calls CloudPilot and does only what you approved. No port is opened for it."
      />
      <Suspense fallback={<Skeleton className="h-64 w-full rounded-xl" />}>
        <Servers />
      </Suspense>
    </>
  )
}

async function Servers() {
  const teams = await getTeams()
  if (!teams.ok) return <ErrorState failure={teams} />
  const lists = await Promise.all(
    // somebody of one client has no part in where the team's applications run
    teams.data
      .filter((team) => may(team, 'team'))
      .map(async (team) => {
        const servers = await apiGet(`/teams/${team.id}/servers`, ServerSchema.array())
        return { team, servers, clients: await clientNames(team.id, servers.ok ? servers.data : []) }
      })
  )
  const adminTeams = teams.data.filter((team) => may(team, 'connections'))

  return (
    <div className="space-y-8">
      {adminTeams.length ? <AddServer teams={adminTeams} /> : null}
      {lists.map(({ team, servers, clients }) => (
        <Section key={team.id} id={`servers-${team.id}`} title={lists.length > 1 ? `Servers of ${team.name}` : 'Connected'}>
          {!servers.ok ? (
            <ErrorState failure={servers} />
          ) : servers.data.length ? (
            <ul className="grid gap-4 wide:grid-cols-2">
              {servers.data.map((server) => (
                <ServerCard
                  key={server.id}
                  initial={server}
                  client={(server.client_id && clients.get(server.client_id)) || null}
                  canAdmin={may(team, 'connections')}
                />
              ))}
            </ul>
          ) : (
            <EmptyState title="No server yet">
              Ubuntu 22.04, 24.04 or 26.04, Debian 12 or 13, or RHEL, Rocky or AlmaLinux 8, 9 or 10, with at least 1 GB of memory.
            </EmptyState>
          )}
        </Section>
      ))}
    </div>
  )
}

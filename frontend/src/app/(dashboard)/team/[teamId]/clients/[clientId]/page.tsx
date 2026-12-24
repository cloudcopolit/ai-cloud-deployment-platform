import Link from '@/components/app/link'
import { Suspense } from 'react'

import { Cell, Cells } from '@/components/app/cells'
import { PageHeader } from '@/components/app/page-header'
import { ErrorState } from '@/components/app/states'
import { CostsByMonth } from '@/components/charts/costs-by-month'
import { Button } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'
import { AwsAccountSchema, ClientSchema, ProjectSchema, ServerSchema, TeamMemberSchema, TeamSchema } from '@/lib/api/schemas'
import { apiGet } from '@/lib/api/server'
import { formatUsd } from '@/lib/format'
import { may } from '@/lib/permissions'
import { ClientPeople } from './_components/client-people'
import { ClientSettings } from './_components/client-settings'
import { ClientThings } from './_components/client-things'

export const metadata = { title: 'Client' }

type Params = Promise<{ teamId: string; clientId: string }>

export default function ClientPage({ params }: { params: Params }) {
  return (
    <Suspense fallback={<Skeleton className="h-96 w-full rounded-xl" />}>
      <ClientContent params={params} />
    </Suspense>
  )
}

async function ClientContent({ params }: { params: Params }) {
  const { teamId, clientId } = await params
  const of = `/teams/${teamId}`
  const [client, team, projects, accounts, servers, members] = await Promise.all([
    apiGet(`/clients/${clientId}`, ClientSchema),
    apiGet(of, TeamSchema),
    apiGet(`${of}/projects`, ProjectSchema.array()),
    apiGet(`${of}/aws-accounts`, AwsAccountSchema.array()),
    apiGet(`${of}/servers`, ServerSchema.array()),
    apiGet(`${of}/members`, TeamMemberSchema.array())
  ])
  if (!client.ok) return <ErrorState failure={client} />
  if (!team.ok) return <ErrorState failure={team} />
  const c = client.data
  const changes = may(team.data, 'environments')
  return (
    <>
      <PageHeader
        title={<bdi>{c.name}</bdi>}
        description="What belongs to this client does not mix with the others."
        actions={
          <Button asChild>
            <Link href={`/team/${teamId}/clients/${c.id}/report`}>Report of this month</Link>
          </Button>
        }
      />
      <Cells label="This client in short" className="md:grid-cols-4! wide:grid-cols-4!">
        <Cell label="Projects">{c.projects.length}</Cell>
        <Cell label="Environments that run">{c.running}</Cell>
        <Cell label="Problems now">{c.open_alerts ? <span className="text-destructive">{c.open_alerts}</span> : 'None'}</Cell>
        <Cell label="AWS this month">{formatUsd(c.aws_usd)}</Cell>
      </Cells>
      <CostsByMonth path={`/clients/${c.id}`} />
      <ClientThings
        client={c}
        changes={changes}
        connects={may(team.data, 'connections')}
        projects={projects.ok ? projects.data : []}
        places={[
          ...(accounts.ok ? accounts.data : [])
            .filter((a) => a.status !== 'DISCONNECTED')
            .map((a) => ({ kind: 'aws' as const, id: a.id, name: a.aws_account_id, client_id: a.client_id })),
          ...(servers.ok ? servers.data : []).map((s) => ({
            kind: 'server' as const,
            id: s.id,
            name: s.name,
            client_id: s.client_id
          }))
        ]}
      />
      <ClientPeople
        teamId={teamId}
        client={c}
        invites={may(team.data, 'members')}
        members={(members.ok ? members.data : []).filter((m) => m.client_id === c.id)}
      />
      {changes ? <ClientSettings client={c} /> : null}
    </>
  )
}

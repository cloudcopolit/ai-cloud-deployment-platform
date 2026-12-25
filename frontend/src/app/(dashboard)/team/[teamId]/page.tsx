import Link from '@/components/app/link'
import { Suspense } from 'react'

import { PageHeader } from '@/components/app/page-header'
import { ErrorState } from '@/components/app/states'
import { Button } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'
import {
  ApiTokenSchema,
  AuditActionsSchema,
  AuditPageSchema,
  BillingSchema,
  ChannelsSchema,
  ClientSchema,
  CodeAccessSchema,
  InvitationSchema,
  ProjectSchema,
  RoleExceptionSchema,
  ConnectedAppsSchema,
  SupportSchema,
  TeamMemberSchema,
  TeamSchema
} from '@/lib/api/schemas'
import { apiGet } from '@/lib/api/server'
import { may, ROLE_TEXT } from '@/lib/permissions'
import { whoIsThis } from '@/lib/session'
import { TeamTabs } from './_components/team-tabs'
import { TEAM_TABS } from './_components/tab-names'

export const metadata = { title: 'Members and access' }

type Params = Promise<{ teamId: string }>
type Search = Promise<{ tab?: string; client?: string }>

export default function TeamPage({ params, searchParams }: { params: Params; searchParams: Search }) {
  return (
    <Suspense fallback={<Skeleton className="h-96 w-full rounded-xl" />}>
      <TeamContent params={params} searchParams={searchParams} />
    </Suspense>
  )
}

async function TeamContent({ params, searchParams }: { params: Params; searchParams: Search }) {
  const [{ teamId }, { tab = 'members', client = '' }] = await Promise.all([params, searchParams])
  const path = `/teams/${teamId}`
  const [team, who] = await Promise.all([apiGet(path, TeamSchema), whoIsThis()])
  if (!team.ok) return <ErrorState failure={team} />
  const manages = may(team.data, 'members')
  const reads = may(team.data, 'audit')
  // admins see what the team pays; owners and the billing role change it
  const pays = may(team.data, 'billing') || team.data.role === 'ADMIN'
  const [
    members,
    clients,
    tokens,
    channels,
    projects,
    billing,
    invitations,
    exceptions,
    support,
    connected,
    gitlab,
    audit,
    actions
  ] = await Promise.all([
    apiGet(`${path}/members`, TeamMemberSchema.array()),
    may(team.data, 'team') ? apiGet(`${path}/clients`, ClientSchema.array()) : null,
    apiGet(`${path}/tokens`, ApiTokenSchema.array()),
    apiGet(`${path}/channels`, ChannelsSchema),
    apiGet(`${path}/projects`, ProjectSchema.array()),
    pays ? apiGet(`${path}/billing`, BillingSchema) : null,
    manages ? apiGet(`${path}/invitations`, InvitationSchema.array()) : null,
    manages ? apiGet(`${path}/exceptions`, RoleExceptionSchema.array()) : null,
    may(team.data, 'own') ? apiGet(`${path}/support`, SupportSchema) : null,
    apiGet(`${path}/apps`, ConnectedAppsSchema),
    apiGet(`${path}/gitlab`, CodeAccessSchema),
    reads ? apiGet(`${path}/audit`, AuditPageSchema) : null,
    reads ? apiGet(`${path}/audit/actions`, AuditActionsSchema) : null
  ])
  if (!members.ok) return <ErrorState failure={members} />
  const own = ROLE_TEXT[team.data.role]

  return (
    <>
      <PageHeader
        title={team.data.name}
        description={
          team.data.client
            ? `You see the projects of ${team.data.client.name}. Your role there: ${own.label}. ${own.text}`
            : `Your role: ${own.label}. ${own.text}`
        }
        actions={
          team.data.client ? (
            <Button asChild>
              <Link href={`/team/${teamId}/clients/${team.data.client.id}/report`}>Report of this month</Link>
            </Button>
          ) : null
        }
      />
      <TeamTabs
        team={team.data}
        myId={who.state === 'in' ? who.user.id : ''}
        members={members.data}
        clients={clients?.ok ? clients.data : null}
        inviteTo={client}
        tokens={tokens.ok ? tokens.data : []}
        invitations={invitations?.ok ? invitations.data : []}
        exceptions={exceptions?.ok ? exceptions.data : []}
        projects={projects.ok ? projects.data : []}
        channels={channels.ok ? channels.data : null}
        billing={billing?.ok ? billing.data : null}
        support={support?.ok ? support.data : null}
        connected={connected.ok ? connected.data : null}
        gitlab={gitlab.ok ? gitlab.data : null}
        audit={audit?.ok ? audit.data : null}
        actions={actions?.ok ? actions.data.actions : []}
        initialTab={(TEAM_TABS as readonly string[]).includes(tab) ? tab : 'members'}
      />
    </>
  )
}

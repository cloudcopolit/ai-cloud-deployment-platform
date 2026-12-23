import { Suspense } from 'react'

import { PageHeader } from '@/components/app/page-header'
import { ErrorState } from '@/components/app/states'
import { Skeleton } from '@/components/ui/skeleton'
import {
  ApiTokenSchema,
  AuditActionsSchema,
  AuditPageSchema,
  InvitationSchema,
  ProjectSchema,
  RoleExceptionSchema,
  TeamMemberSchema,
  TeamSchema
} from '@/lib/api/schemas'
import { apiGet } from '@/lib/api/server'
import { may, ROLE_TEXT } from '@/lib/permissions'
import { whoIsThis } from '@/lib/session'
import { TeamTabs } from './_components/team-tabs'

export const metadata = { title: 'Members and access' }

type Params = Promise<{ teamId: string }>

export default function TeamPage({ params }: { params: Params }) {
  return (
    <Suspense fallback={<Skeleton className="h-96 w-full rounded-2xl" />}>
      <TeamContent params={params} />
    </Suspense>
  )
}

async function TeamContent({ params }: { params: Params }) {
  const { teamId } = await params
  const path = `/teams/${teamId}`
  const [team, who] = await Promise.all([apiGet(path, TeamSchema), whoIsThis()])
  if (!team.ok) return <ErrorState failure={team} />
  const manages = may(team.data, 'members')
  const reads = may(team.data, 'audit')
  const [members, tokens, invitations, exceptions, projects, audit, actions] = await Promise.all([
    apiGet(`${path}/members`, TeamMemberSchema.array()),
    apiGet(`${path}/tokens`, ApiTokenSchema.array()),
    manages ? apiGet(`${path}/invitations`, InvitationSchema.array()) : null,
    manages ? apiGet(`${path}/exceptions`, RoleExceptionSchema.array()) : null,
    manages ? apiGet(`${path}/projects`, ProjectSchema.array()) : null,
    reads ? apiGet(`${path}/audit`, AuditPageSchema) : null,
    reads ? apiGet(`${path}/audit/actions`, AuditActionsSchema) : null
  ])
  if (!members.ok) return <ErrorState failure={members} />
  const own = ROLE_TEXT[team.data.role]

  return (
    <>
      <PageHeader
        title={team.data.name}
        crumbs={[{ label: 'Overview', href: '/dashboard' }, { label: team.data.name }]}
        description={`Your role: ${own.label}. ${own.text}`}
      />
      <TeamTabs
        team={team.data}
        myId={who.state === 'in' ? who.user.id : ''}
        members={members.data}
        tokens={tokens.ok ? tokens.data : []}
        invitations={invitations?.ok ? invitations.data : []}
        exceptions={exceptions?.ok ? exceptions.data : []}
        projects={projects?.ok ? projects.data : []}
        audit={audit?.ok ? audit.data : null}
        actions={actions?.ok ? actions.data.actions : []}
      />
    </>
  )
}

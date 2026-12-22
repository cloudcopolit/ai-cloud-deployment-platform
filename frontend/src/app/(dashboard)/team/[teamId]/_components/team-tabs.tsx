'use client'

import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import type { ApiToken, AuditPage, Invitation, Project, RoleException, Team, TeamMember } from '@/lib/api/schemas'
import { may } from '@/lib/permissions'
import { AuditPanel } from './audit-panel'
import { ExceptionsPanel } from './exceptions-panel'
import { InvitationsPanel } from './invitations-panel'
import { MembersPanel } from './members-panel'
import { TokensPanel } from './tokens-panel'

export function TeamTabs({
  team,
  myId,
  members,
  tokens,
  invitations,
  exceptions,
  projects,
  audit,
  actions
}: {
  team: Team
  myId: string
  members: TeamMember[]
  tokens: ApiToken[]
  invitations: Invitation[]
  exceptions: RoleException[]
  projects: Project[]
  audit: AuditPage | null
  actions: string[]
}) {
  const manages = may(team, 'members')
  return (
    <Tabs defaultValue="members">
      <TabsList aria-label="Team">
        <TabsTrigger value="members">Members</TabsTrigger>
        <TabsTrigger value="tokens">API tokens</TabsTrigger>
        {audit ? <TabsTrigger value="audit">Audit log</TabsTrigger> : null}
      </TabsList>
      <TabsContent value="members" className="space-y-6">
        <MembersPanel team={team} myId={myId} members={members} />
        {manages ? <InvitationsPanel team={team} invitations={invitations} /> : null}
        {manages ? (
          <ExceptionsPanel teamId={team.id} members={members} projects={projects} exceptions={exceptions} />
        ) : null}
      </TabsContent>
      <TabsContent value="tokens">
        <TokensPanel teamId={team.id} myId={myId} tokens={tokens} />
      </TabsContent>
      {audit ? (
        <TabsContent value="audit">
          <AuditPanel teamId={team.id} members={members} actions={actions} initial={audit} />
        </TabsContent>
      ) : null}
    </Tabs>
  )
}

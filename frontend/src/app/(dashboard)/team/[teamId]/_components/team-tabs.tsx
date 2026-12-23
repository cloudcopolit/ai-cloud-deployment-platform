'use client'

import { EmptyState } from '@/components/app/states'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import type { ApiToken, AuditPage, Channels, Invitation, Project, RoleException, Team, TeamMember } from '@/lib/api/schemas'
import { may } from '@/lib/permissions'
import { AssistantPanel } from './assistant-panel'
import { AuditPanel } from './audit-panel'
import { ExceptionsPanel } from './exceptions-panel'
import { InvitationsPanel } from './invitations-panel'
import { MembersPanel } from './members-panel'
import { NotificationsPanel } from './notifications-panel'
import { TokensPanel } from './tokens-panel'

export function TeamTabs({
  team,
  myId,
  members,
  tokens,
  invitations,
  exceptions,
  projects,
  channels,
  audit,
  actions,
  initialTab
}: {
  team: Team
  myId: string
  members: TeamMember[]
  tokens: ApiToken[]
  invitations: Invitation[]
  exceptions: RoleException[]
  projects: Project[]
  channels: Channels | null
  audit: AuditPage | null
  actions: string[]
  initialTab: string
}) {
  const manages = may(team, 'members')
  // the address keeps the tab, so a link or a reload opens the same one
  function remember(tab: string) {
    window.history.replaceState(null, '', tab === 'members' ? window.location.pathname : `?tab=${tab}`)
  }
  return (
    <Tabs defaultValue={initialTab} onValueChange={remember}>
      <TabsList aria-label="Parts of this team">
        <TabsTrigger value="members">Members</TabsTrigger>
        <TabsTrigger value="notifications">Notifications</TabsTrigger>
        <TabsTrigger value="tokens">API tokens</TabsTrigger>
        <TabsTrigger value="assistant">Assistant</TabsTrigger>
        {audit ? <TabsTrigger value="audit">Audit log</TabsTrigger> : null}
      </TabsList>
      <TabsContent value="members" className="space-y-8">
        <MembersPanel team={team} myId={myId} members={members} />
        {manages ? <InvitationsPanel team={team} invitations={invitations} /> : null}
        {manages ? <ExceptionsPanel teamId={team.id} members={members} projects={projects} exceptions={exceptions} /> : null}
      </TabsContent>
      <TabsContent value="notifications">
        {channels ? (
          <NotificationsPanel team={team} myId={myId} projects={projects} data={channels} />
        ) : (
          <EmptyState title="This could not be read">Load the page again.</EmptyState>
        )}
      </TabsContent>
      <TabsContent value="tokens">
        <TokensPanel teamId={team.id} myId={myId} tokens={tokens} />
      </TabsContent>
      <TabsContent value="assistant">
        <AssistantPanel team={team} />
      </TabsContent>
      {audit ? (
        <TabsContent value="audit">
          <AuditPanel teamId={team.id} myId={myId} members={members} actions={actions} initial={audit} />
        </TabsContent>
      ) : null}
    </Tabs>
  )
}

'use client'

import Link from '@/components/app/link'

import { EmptyState } from '@/components/app/states'
import { Button } from '@/components/ui/button'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import type {
  ApiToken,
  AuditPage,
  Billing,
  Channels,
  Client,
  CodeAccess,
  Invitation,
  Project,
  RoleException,
  ConnectedApps,
  Support,
  Team,
  TeamMember
} from '@/lib/api/schemas'
import { may } from '@/lib/permissions'
import { AppsPanel } from './apps-panel'
import { AssistantPanel } from './assistant-panel'
import { AuditPanel } from './audit-panel'
import { BillingPanel } from './billing-panel'
import { ClientsPanel } from './clients-panel'
import { ExceptionsPanel } from './exceptions-panel'
import { GitLabPanel } from './gitlab-panel'
import { InvitationsPanel } from './invitations-panel'
import { MembersPanel } from './members-panel'
import { NotificationsPanel } from './notifications-panel'
import { SupportPanel } from './support-panel'
import { TokensPanel } from './tokens-panel'

export function TeamTabs({
  team,
  myId,
  members,
  clients,
  inviteTo,
  tokens,
  invitations,
  exceptions,
  projects,
  channels,
  billing,
  support,
  connected,
  gitlab,
  audit,
  actions,
  initialTab
}: {
  team: Team
  myId: string
  members: TeamMember[]
  /** null: this person was invited to one of them */
  clients: Client[] | null
  /** the client whose page led here to invite somebody */
  inviteTo: string
  tokens: ApiToken[]
  invitations: Invitation[]
  exceptions: RoleException[]
  projects: Project[]
  channels: Channels | null
  billing: Billing | null
  support: Support | null
  connected: ConnectedApps | null
  gitlab: CodeAccess | null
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
        {clients && (clients.length || may(team, 'environments')) ? <TabsTrigger value="clients">Clients</TabsTrigger> : null}
        <TabsTrigger value="notifications">Notifications</TabsTrigger>
        <TabsTrigger value="tokens">API tokens</TabsTrigger>
        <TabsTrigger value="assistant">Assistant</TabsTrigger>
        {billing ? <TabsTrigger value="billing">Billing</TabsTrigger> : null}
        {audit ? <TabsTrigger value="audit">Audit log</TabsTrigger> : null}
      </TabsList>
      <TabsContent value="members" className="space-y-8">
        <MembersPanel team={team} myId={myId} members={members} clients={clients ?? []} />
        {manages ? <InvitationsPanel team={team} invitations={invitations} clients={clients ?? []} inviteTo={inviteTo} /> : null}
        {manages ? <ExceptionsPanel teamId={team.id} members={members} projects={projects} exceptions={exceptions} /> : null}
        {gitlab ? <GitLabPanel team={team} gitlab={gitlab} /> : null}
        {support ? <SupportPanel team={team} support={support} /> : null}
        {may(team, 'own') ? (
          <p className="flex flex-wrap items-center justify-between gap-4 border-t pt-5 text-sm text-muted-foreground">
            You do not need this team any more? What runs can go on without CloudPilot.
            <Button asChild variant="outline">
              <Link href={`/team/${team.id}/close`}>Close the team…</Link>
            </Button>
          </p>
        ) : null}
      </TabsContent>
      {clients ? (
        <TabsContent value="clients">
          <ClientsPanel team={team} clients={clients} />
        </TabsContent>
      ) : null}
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
      <TabsContent value="assistant" className="space-y-6">
        <AssistantPanel team={team} />
        {connected ? <AppsPanel team={team} connected={connected} /> : null}
      </TabsContent>
      {billing ? (
        <TabsContent value="billing">
          <BillingPanel team={team} billing={billing} />
        </TabsContent>
      ) : null}
      {audit ? (
        <TabsContent value="audit">
          <AuditPanel teamId={team.id} myId={myId} members={members} actions={actions} initial={audit} />
        </TabsContent>
      ) : null}
    </Tabs>
  )
}

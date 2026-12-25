import Link from '@/components/app/link'

import { Section } from '@/components/app/section'
import { EmptyState } from '@/components/app/states'
import { Button } from '@/components/ui/button'
import type { Client, TeamMember } from '@/lib/api/schemas'
import { ROLE_TEXT } from '@/lib/permissions'

/** Who was invited to this client only. They are members like the others, and removed there. */
export function ClientPeople({
  teamId,
  client,
  members,
  invites
}: {
  teamId: string
  client: Client
  members: TeamMember[]
  invites: boolean
}) {
  return (
    <Section id="client-people" title="People of this client">
      {members.length ? (
        <ul className="divide-y rounded-xl border">
          {members.map((m) => (
            <li key={m.user_id} className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1 px-4 py-3">
              <span className="min-w-0 break-words">
                <span className="font-medium">{m.name ?? m.email}</span>
                {m.name && m.email ? <span className="text-sm text-muted-foreground"> {m.email}</span> : null}
              </span>
              <span className="text-sm text-muted-foreground">{ROLE_TEXT[m.role].label}</span>
            </li>
          ))}
        </ul>
      ) : (
        <EmptyState title="Nobody of this client is here">
          Somebody you invite for {client.name} sees its projects and reports, and nothing else of your team. An approver can
          approve plans for them.
        </EmptyState>
      )}
      {invites ? (
        <Button asChild variant="outline">
          <Link href={`/team/${teamId}?client=${client.id}#invite-somebody`}>Invite somebody of this client</Link>
        </Button>
      ) : null}
    </Section>
  )
}

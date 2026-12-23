import { useRouter } from 'next/navigation'
import { z } from 'zod'

import { ConfirmAction } from '@/components/app/confirm-action'
import { DataTable } from '@/components/app/data-table'
import { Disclosure } from '@/components/app/disclosure'
import { Section } from '@/components/app/section'
import { ErrorState } from '@/components/app/states'
import { Time } from '@/components/app/time'
import { RoleSelect } from '@/components/team/role-select'
import { Button } from '@/components/ui/button'
import { ROLES, TeamMemberSchema, type Client, type Team, type TeamMember } from '@/lib/api/schemas'
import { may, ROLE_TEXT, rolesNotFor } from '@/lib/permissions'
import { useChange } from './use-change'

export function MembersPanel({
  team,
  myId,
  members,
  clients
}: {
  team: Team
  myId: string
  members: TeamMember[]
  clients: Client[]
}) {
  const router = useRouter()
  const { busy, failure, change } = useChange()
  const manages = may(team, 'members')
  const owns = may(team, 'own')
  const pathOf = (m: TeamMember) => `/teams/${team.id}/members/${m.user_id}`
  const nameOf = (m: TeamMember) => m.name ?? m.email ?? 'Somebody without a name'
  const seesOf = (m: TeamMember) =>
    m.client_id ? `Only ${clients.find((one) => one.id === m.client_id)?.name ?? 'one client'}` : 'The whole team'
  const changeable = (m: TeamMember) => manages && m.user_id !== myId && (owns || m.role !== 'OWNER')

  return (
    <Section id="people" title="People">
      {failure ? <ErrorState failure={failure} /> : null}
      <DataTable
        caption="People in this team"
        rows={members}
        rowKey={(m) => m.user_id}
        empty={null}
        columns={[
          {
            id: 'name',
            header: 'Name',
            lead: true,
            by: nameOf,
            cell: (m) => (
              <>
                <span className="block font-medium break-words">
                  {nameOf(m)}
                  {m.user_id === myId ? <span className="font-normal text-muted-foreground"> (you)</span> : null}
                </span>
                <span className="block text-xs break-all text-muted-foreground">{m.email ?? 'no e-mail address'}</span>
              </>
            )
          },
          {
            id: 'role',
            header: 'Role',
            by: (m) => ROLES.indexOf(m.role),
            cell: (m) =>
              changeable(m) ? (
                <div className="w-40">
                  <RoleSelect
                    label={`Role of ${nameOf(m)}`}
                    value={m.role}
                    without={rolesNotFor(m.client_id !== null, owns)}
                    disabled={busy}
                    onChange={(role) => void change('PATCH', pathOf(m), TeamMemberSchema, { role })}
                  />
                </div>
              ) : (
                ROLE_TEXT[m.role].label
              )
          },
          ...(clients.length
            ? [
                {
                  id: 'sees',
                  header: 'Sees',
                  by: seesOf,
                  cell: seesOf
                }
              ]
            : []),
          ...(manages
            ? [
                {
                  id: 'factor',
                  header: 'Second factor',
                  by: (m: TeamMember) => String(m.second_factor),
                  cell: (m: TeamMember) => (m.second_factor === null ? 'Not known' : m.second_factor ? 'On' : 'Off')
                }
              ]
            : []),
          { id: 'since', header: 'Since', by: (m) => m.joined_at, cell: (m) => <Time at={m.joined_at} /> },
          {
            id: 'leave',
            header: 'Access',
            align: 'end',
            cell: (m) => {
              const me = m.user_id === myId
              if (!me && !changeable(m)) return null
              return (
                <ConfirmAction
                  strength="ask"
                  title={me ? `Leave ${team.name}?` : `Remove ${nameOf(m)}?`}
                  consequences={
                    <p>
                      {me ? 'You no longer see this team.' : 'They no longer see this team.'} Tokens and messages to{' '}
                      {me ? 'you' : 'them'} stop at once. What was done stays in the audit log, and coming back takes an
                      invitation.
                    </p>
                  }
                  cancel={me ? 'Stay' : 'Keep them'}
                  confirm={me ? 'Leave the team' : 'Remove'}
                  working={me ? 'Leaving…' : 'Removing…'}
                  onConfirm={async () => {
                    const left = await change('DELETE', pathOf(m), z.unknown())
                    if (left === null) return 'It did not work. The page says why.'
                    if (me) router.push('/dashboard')
                  }}
                >
                  <Button variant="outline" size="sm" disabled={busy}>
                    {me ? 'Leave…' : 'Remove…'}
                    {me ? null : <span className="sr-only"> {nameOf(m)}</span>}
                  </Button>
                </ConfirmAction>
              )
            }
          }
        ]}
      />
      <Disclosure title="What each role may do">
        <dl className="grid gap-x-4 gap-y-1.5 text-sm sm:grid-cols-[7rem_1fr]">
          {ROLES.map((role) => (
            <div key={role} className="contents">
              <dt className="font-medium">{ROLE_TEXT[role].label}</dt>
              <dd className="text-muted-foreground">{ROLE_TEXT[role].text}</dd>
            </div>
          ))}
        </dl>
        <p className="mt-2 text-sm text-muted-foreground">
          A role counts for the whole team. A project or an environment can have exceptions.
        </p>
        {manages ? (
          <p className="mt-2 text-sm text-muted-foreground">
            Whether somebody has a second factor is what GitHub or GitLab said when they last signed in. Google does not say.
          </p>
        ) : null}
      </Disclosure>
    </Section>
  )
}

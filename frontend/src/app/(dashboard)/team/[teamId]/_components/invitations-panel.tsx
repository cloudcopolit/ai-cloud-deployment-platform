import { useState } from 'react'
import { z } from 'zod'

import { ConfirmAction } from '@/components/app/confirm-action'
import { CopyOnce } from '@/components/app/copy-once'
import { Field } from '@/components/app/field'
import { ErrorState } from '@/components/app/states'
import { Time } from '@/components/app/time'
import { Panel } from '@/components/deployments/panel'
import { RoleSelect } from '@/components/team/role-select'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Select } from '@/components/ui/select'
import { InvitationCreatedSchema, type Client, type Invitation, type Role, type Team } from '@/lib/api/schemas'
import { CLIENT_ROLES, may, ROLE_TEXT, rolesNotFor } from '@/lib/permissions'
import { useChange } from './use-change'

export function InvitationsPanel({
  team,
  invitations,
  clients,
  inviteTo
}: {
  team: Team
  invitations: Invitation[]
  clients: Client[]
  inviteTo: string
}) {
  const [person, setPerson] = useState('')
  const [client, setClient] = useState(clients.some((one) => one.id === inviteTo) ? inviteTo : '')
  const [role, setRole] = useState<Role>(client ? 'VIEWER' : 'DEVELOPER')
  const [made, setMade] = useState<{ link: string; person: string } | null>(null)
  const { busy, failure, change } = useChange()
  const path = `/teams/${team.id}/invitations`

  async function invite() {
    const name = person.trim()
    const who = name.replace(/^@/, '').includes('@') ? { email: name } : { github_login: name }
    const created = await change('POST', path, InvitationCreatedSchema, { ...who, role, client_id: client || null })
    if (!created) return
    setMade({ link: created.link, person: created.email ?? `@${created.github_login ?? ''}` })
    setPerson('')
  }

  return (
    <Panel title="Invite somebody" description="You get a link for this one person. It works once, for seven days.">
      <form
        className="flex flex-wrap items-end gap-3"
        onSubmit={(event) => {
          event.preventDefault()
          void invite()
        }}
      >
        <Field label="Email address or GitHub login" className="min-w-56 flex-1">
          {(control) => (
            <Input
              {...control}
              required
              autoComplete="off"
              placeholder="mona@example.com or @octocat"
              value={person}
              onChange={(event) => setPerson(event.target.value)}
            />
          )}
        </Field>
        <Field label="Role" className="w-40">
          {(control) => (
            <RoleSelect {...control} value={role} without={rolesNotFor(client !== '', may(team, 'own'))} onChange={setRole} />
          )}
        </Field>
        {clients.length ? (
          <Field label="Sees" className="w-52">
            {(control) => (
              <Select
                {...control}
                value={client}
                onChange={(event) => {
                  setClient(event.target.value)
                  if (event.target.value && !CLIENT_ROLES.includes(role)) setRole('VIEWER')
                }}
              >
                <option value="">The whole team</option>
                {clients.map((one) => (
                  <option key={one.id} value={one.id}>
                    Only {one.name}
                  </option>
                ))}
              </Select>
            )}
          </Field>
        ) : null}
        <Button type="submit" disabled={busy}>
          Make the link
        </Button>
      </form>
      <p className="text-xs text-muted-foreground">
        {ROLE_TEXT[role].text}
        {client ? ' Only in projects of this client. They do not learn who else you work for.' : ''}
      </p>
      {failure ? <ErrorState failure={failure} /> : null}
      {made ? (
        <CopyOnce label="Invitation link" value={made.link}>
          Send this link to {made.person}. It is shown only now.
        </CopyOnce>
      ) : null}
      {invitations.length ? (
        <ul className="divide-y border-t">
          {invitations.map((i) => {
            const who = i.email ?? `@${i.github_login ?? ''}`
            return (
              <li key={i.id} className="flex flex-wrap items-center gap-3 py-2.5 text-sm">
                <span className="min-w-0 flex-1 basis-48 break-words">
                  {who}, {ROLE_TEXT[i.role].label}
                  {i.client_id ? `, only ${clients.find((one) => one.id === i.client_id)?.name ?? 'one client'}` : ''}
                  <span className="block text-xs text-muted-foreground">
                    Ends <Time at={i.expires_at} />
                  </span>
                </span>
                <ConfirmAction
                  strength="ask"
                  title={`Withdraw the invitation of ${who}?`}
                  consequences={<p>The link stops working. You can invite them again.</p>}
                  confirm="Withdraw"
                  working="Withdrawing…"
                  onConfirm={async () => {
                    const gone = await change('DELETE', `${path}/${i.id}`, z.unknown())
                    if (gone === null) return 'It did not work. The page says why.'
                  }}
                >
                  <Button variant="outline" size="sm" disabled={busy}>
                    Withdraw…<span className="sr-only"> the invitation of {who}</span>
                  </Button>
                </ConfirmAction>
              </li>
            )
          })}
        </ul>
      ) : null}
    </Panel>
  )
}

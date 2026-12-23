import { useId, useState } from 'react'
import { z } from 'zod'

import { CopyOnce } from '@/components/app/copy-once'
import { ErrorState } from '@/components/app/states'
import { Panel } from '@/components/deployments/panel'
import { RoleSelect } from '@/components/team/role-select'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { InvitationCreatedSchema, type Invitation, type Role, type Team } from '@/lib/api/schemas'
import { may, ROLE_TEXT } from '@/lib/permissions'
import { useChange } from './use-change'

export function InvitationsPanel({ team, invitations }: { team: Team; invitations: Invitation[] }) {
  const id = useId()
  const [person, setPerson] = useState('')
  const [role, setRole] = useState<Role>('DEVELOPER')
  const [made, setMade] = useState<{ link: string; person: string } | null>(null)
  const { busy, failure, change } = useChange()
  const path = `/teams/${team.id}/invitations`

  async function invite() {
    const name = person.trim()
    const who = name.replace(/^@/, '').includes('@') ? { email: name } : { github_login: name }
    const created = await change('POST', path, InvitationCreatedSchema, { ...who, role })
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
        <div className="min-w-56 flex-1 space-y-1.5">
          <Label htmlFor={`${id}-person`}>Email address or GitHub login</Label>
          <Input
            id={`${id}-person`}
            required
            autoComplete="off"
            placeholder="mona@example.com or @octocat"
            value={person}
            onChange={(event) => setPerson(event.target.value)}
          />
        </div>
        <div className="w-40 space-y-1.5">
          <Label htmlFor={`${id}-role`}>Role</Label>
          <RoleSelect id={`${id}-role`} value={role} without={may(team, 'own') ? [] : ['OWNER']} onChange={setRole} />
        </div>
        <Button type="submit" size="lg" disabled={busy}>
          Make the link
        </Button>
      </form>
      <p className="text-xs text-muted-foreground">{ROLE_TEXT[role].text}</p>
      {failure ? <ErrorState failure={failure} /> : null}
      {made ? (
        <CopyOnce label="Invitation link" value={made.link}>
          Send this link to {made.person}. It is shown only now.
        </CopyOnce>
      ) : null}
      {invitations.length ? (
        <ul className="divide-y border-t pt-1">
          {invitations.map((i) => {
            const who = i.email ?? `@${i.github_login ?? ''}`
            return (
              <li key={i.id} className="flex flex-wrap items-center gap-3 py-2.5 text-sm">
                <span className="min-w-0 flex-1 truncate">
                  {who} · {ROLE_TEXT[i.role].label}
                  <span className="block text-xs text-muted-foreground">
                    Open until {new Date(i.expires_at).toLocaleDateString()}
                  </span>
                </span>
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  disabled={busy}
                  aria-label={`Withdraw the invitation of ${who}`}
                  onClick={() => void change('DELETE', `${path}/${i.id}`, z.unknown())}
                >
                  Withdraw
                </Button>
              </li>
            )
          })}
        </ul>
      ) : null}
    </Panel>
  )
}

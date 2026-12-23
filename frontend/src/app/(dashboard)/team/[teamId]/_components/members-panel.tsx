import { useRouter } from 'next/navigation'
import { useState } from 'react'
import { z } from 'zod'

import { ErrorState } from '@/components/app/states'
import { Panel } from '@/components/deployments/panel'
import { RoleSelect } from '@/components/team/role-select'
import { Button } from '@/components/ui/button'
import { ROLES, TeamMemberSchema, type Team, type TeamMember } from '@/lib/api/schemas'
import { may, ROLE_TEXT } from '@/lib/permissions'
import { useChange } from './use-change'

/** Asks once more before somebody loses their access. */
function RemoveButton({ label, question, busy, onConfirm }: { label: string; question: string; busy: boolean; onConfirm: () => void }) {
  const [asking, setAsking] = useState(false)
  return asking ? (
    <span className="flex flex-wrap items-center gap-2 text-sm">
      {question}
      <Button type="button" variant="destructive" size="sm" disabled={busy} onClick={onConfirm}>
        Yes
      </Button>
      <Button type="button" variant="outline" size="sm" onClick={() => setAsking(false)}>
        No
      </Button>
    </span>
  ) : (
    <Button type="button" variant="outline" size="sm" disabled={busy} onClick={() => setAsking(true)}>
      {label}
    </Button>
  )
}

export function MembersPanel({ team, myId, members }: { team: Team; myId: string; members: TeamMember[] }) {
  const router = useRouter()
  const { busy, failure, change } = useChange()
  const manages = may(team, 'members')
  const owns = may(team, 'own')

  return (
    <Panel title="People" description="A role counts for the whole team. A project or an environment can have exceptions.">
      {failure ? <ErrorState failure={failure} /> : null}
      <ul className="divide-y">
        {members.map((m) => {
          const name = m.name ?? m.email ?? 'Unknown'
          const isMe = m.user_id === myId
          const changeable = manages && !isMe && (owns || m.role !== 'OWNER')
          const path = `/teams/${team.id}/members/${m.user_id}`
          return (
            <li key={m.user_id} className="flex flex-wrap items-center gap-x-4 gap-y-2 py-3 first:pt-0 last:pb-0">
              <div className="min-w-0 basis-full sm:flex-1 sm:basis-0">
                <p className="truncate text-sm font-medium">
                  {name} {isMe ? <span className="font-normal text-muted-foreground">(you)</span> : null}
                </p>
                <p className="truncate text-xs text-muted-foreground">{m.email ?? 'no email address'}</p>
              </div>
              {changeable ? (
                <div className="w-40">
                  <RoleSelect
                    label={`Role of ${name}`}
                    value={m.role}
                    without={owns ? [] : ['OWNER']}
                    disabled={busy}
                    onChange={(role) => void change('PATCH', path, TeamMemberSchema, { role })}
                  />
                </div>
              ) : (
                <span className="text-sm">{ROLE_TEXT[m.role].label}</span>
              )}
              {changeable || isMe ? (
                <RemoveButton
                  label={isMe ? 'Leave' : 'Remove'}
                  question={isMe ? 'Leave this team?' : `Remove ${name}? Their tokens stop working.`}
                  busy={busy}
                  onConfirm={() =>
                    void change('DELETE', path, z.unknown()).then((left) => {
                      if (isMe && left !== null) router.push('/dashboard')
                    })
                  }
                />
              ) : null}
            </li>
          )
        })}
      </ul>
      <details className="text-sm">
        <summary className="cursor-pointer text-muted-foreground">What each role may do</summary>
        <dl className="mt-2 grid gap-x-4 gap-y-1.5 sm:grid-cols-[7rem_1fr]">
          {ROLES.map((role) => (
            <div key={role} className="contents">
              <dt className="font-medium">{ROLE_TEXT[role].label}</dt>
              <dd className="text-muted-foreground">{ROLE_TEXT[role].text}</dd>
            </div>
          ))}
        </dl>
      </details>
    </Panel>
  )
}

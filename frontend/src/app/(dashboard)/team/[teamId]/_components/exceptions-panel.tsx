import { useEffect, useId, useState } from 'react'
import { z } from 'zod'

import { ErrorState } from '@/components/app/states'
import { Panel } from '@/components/deployments/panel'
import { RoleSelect } from '@/components/team/role-select'
import { Button } from '@/components/ui/button'
import { Label } from '@/components/ui/label'
import { Select } from '@/components/ui/select'
import { apiFetch } from '@/lib/api/client'
import {
  EnvironmentSchema,
  RoleExceptionSchema,
  type Environment,
  type Project,
  type Role,
  type RoleException,
  type TeamMember
} from '@/lib/api/schemas'
import { ROLE_TEXT } from '@/lib/permissions'
import { useChange } from './use-change'

/** Another role for one person in one project or environment. */
export function ExceptionsPanel({
  teamId,
  members,
  projects,
  exceptions
}: {
  teamId: string
  members: TeamMember[]
  projects: Project[]
  exceptions: RoleException[]
}) {
  const id = useId()
  const people = members.filter((m) => m.role !== 'OWNER')
  const [userId, setUserId] = useState(people[0]?.user_id ?? '')
  const [projectId, setProjectId] = useState(projects[0]?.id ?? '')
  const [environments, setEnvironments] = useState<Environment[]>([])
  const [environmentId, setEnvironmentId] = useState('')
  const [role, setRole] = useState<Role>('VIEWER')
  const { busy, failure, change } = useChange()
  const path = `/teams/${teamId}/exceptions`

  useEffect(() => {
    if (!projectId) return
    const controller = new AbortController()
    apiFetch(`/projects/${projectId}/environments`, EnvironmentSchema.array(), { signal: controller.signal })
      .then((result) => setEnvironments(result.ok ? result.data : []))
      .catch(() => undefined) // another project was chosen
    return () => controller.abort()
  }, [projectId])

  return (
    <Panel
      title="Exceptions"
      description="Another role for one person in one project or environment. For example: a developer who may only look at production."
    >
      {people.length && projects.length ? (
        <form
          className="grid items-end gap-3 sm:grid-cols-2 lg:grid-cols-5"
          onSubmit={(event) => {
            event.preventDefault()
            void change('POST', path, RoleExceptionSchema, {
              user_id: userId,
              project_id: projectId,
              environment_id: environmentId || null,
              role
            })
          }}
        >
          <div className="space-y-1.5">
            <Label htmlFor={`${id}-user`}>Person</Label>
            <Select id={`${id}-user`} value={userId} onChange={(event) => setUserId(event.target.value)}>
              {people.map((m) => (
                <option key={m.user_id} value={m.user_id}>
                  {m.name ?? m.email}
                </option>
              ))}
            </Select>
          </div>
          <div className="space-y-1.5">
            <Label htmlFor={`${id}-project`}>Project</Label>
            <Select
              id={`${id}-project`}
              value={projectId}
              onChange={(event) => {
                setProjectId(event.target.value)
                setEnvironmentId('')
              }}
            >
              {projects.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name}
                </option>
              ))}
            </Select>
          </div>
          <div className="space-y-1.5">
            <Label htmlFor={`${id}-environment`}>Environment</Label>
            <Select id={`${id}-environment`} value={environmentId} onChange={(event) => setEnvironmentId(event.target.value)}>
              <option value="">All of them</option>
              {environments.map((e) => (
                <option key={e.id} value={e.id}>
                  {e.name}
                </option>
              ))}
            </Select>
          </div>
          <div className="space-y-1.5">
            <Label htmlFor={`${id}-role`}>Role there</Label>
            <RoleSelect id={`${id}-role`} value={role} without={['OWNER']} onChange={setRole} />
          </div>
          <Button type="submit" size="lg" disabled={busy}>
            Add
          </Button>
        </form>
      ) : (
        <p className="text-sm text-muted-foreground">
          Needs a project and somebody who is not an owner. Owners can do everything everywhere.
        </p>
      )}
      {failure ? <ErrorState failure={failure} /> : null}
      {exceptions.length ? (
        <ul className="divide-y border-t pt-1">
          {exceptions.map((x) => {
            const place = x.environment_name ? `${x.project_name}, ${x.environment_name}` : x.project_name
            return (
              <li key={x.id} className="flex flex-wrap items-center gap-3 py-2.5 text-sm">
                <span className="min-w-0 flex-1">
                  {x.user_name} is <strong className="font-medium">{ROLE_TEXT[x.role].label}</strong> in {place}
                </span>
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  disabled={busy}
                  aria-label={`Remove the exception of ${x.user_name ?? 'this person'} in ${place}`}
                  onClick={() => void change('DELETE', `${path}/${x.id}`, z.unknown())}
                >
                  Remove
                </Button>
              </li>
            )
          })}
        </ul>
      ) : null}
    </Panel>
  )
}

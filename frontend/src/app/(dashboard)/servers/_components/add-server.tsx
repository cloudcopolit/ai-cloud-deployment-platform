'use client'

import { useRouter } from 'next/navigation'
import { useCallback, useState } from 'react'

import { Field } from '@/components/app/field'
import { Section } from '@/components/app/section'
import { ErrorState } from '@/components/app/states'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Select } from '@/components/ui/select'
import { apiFetch } from '@/lib/api/client'
import type { ApiFailure } from '@/lib/api/result'
import { InstallCommandSchema, ServerSchema, type InstallCommand, type Team } from '@/lib/api/schemas'
import { usePoll } from '@/lib/use-poll'
import { CommandToRun } from './command-to-run'

export function AddServer({ teams }: { teams: Team[] }) {
  const router = useRouter()
  const [teamId, setTeamId] = useState(teams[0]?.id ?? '')
  const [name, setName] = useState('')
  const [made, setMade] = useState<InstallCommand | null>(null)
  const [busy, setBusy] = useState(false)
  const [failure, setFailure] = useState<ApiFailure | null>(null)

  // the command is used up as soon as the server calls
  const look = useCallback(
    async (signal: AbortSignal) => {
      const server = made ? await apiFetch(`/servers/${made.server.id}`, ServerSchema, { signal }) : null
      const done = Boolean(server?.ok && server.data.status === 'ACTIVE')
      if (done) setMade(null)
      return { done, changed: false }
    },
    [made]
  )
  usePoll(look, { enabled: made !== null, intervalMs: 3000, maxMs: 10_000 })

  async function add(event: React.FormEvent) {
    event.preventDefault()
    setBusy(true)
    setFailure(null)
    const result = await apiFetch(`/teams/${teamId}/servers`, InstallCommandSchema, { method: 'POST', body: { name } })
    setBusy(false)
    if (!result.ok) return setFailure(result)
    setMade(result.data)
    setName('')
    router.refresh()
  }

  return (
    <Section id="add" title="Add a server">
      <form onSubmit={(event) => void add(event)} className="flex flex-wrap items-end gap-3">
        {teams.length > 1 ? (
          <Field label="Team" className="min-w-44">
            {(control) => (
              <Select {...control} value={teamId} onChange={(event) => setTeamId(event.target.value)}>
                {teams.map((team) => (
                  <option key={team.id} value={team.id}>
                    {team.name}
                  </option>
                ))}
              </Select>
            )}
          </Field>
        ) : null}
        <Field label="Name" className="min-w-56">
          {(control) => (
            <Input
              {...control}
              required
              maxLength={60}
              autoComplete="off"
              placeholder="hetzner-1"
              value={name}
              onChange={(event) => setName(event.target.value)}
            />
          )}
        </Field>
        <Button type="submit" disabled={busy}>
          {busy ? 'Adding…' : 'Add server'}
        </Button>
      </form>
      <p className="text-xs text-muted-foreground">You get one command to run on it. It works once, for half an hour.</p>
      {failure ? <ErrorState failure={failure} /> : null}
      {made ? <CommandToRun made={made} /> : null}
    </Section>
  )
}

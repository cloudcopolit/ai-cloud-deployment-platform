'use client'

import { useRouter } from 'next/navigation'
import { useId, useState } from 'react'
import { Plus } from 'lucide-react'

import { Field } from '@/components/app/field'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogTitle, DialogTrigger } from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Select } from '@/components/ui/select'
import { apiFetch } from '@/lib/api/client'
import { ProjectSchema, type Team } from '@/lib/api/schemas'

/** `teams`: those in which this person may make a project. */
export function NewProject({ teams, size }: { teams: Team[]; size?: 'lg' }) {
  const router = useRouter()
  const form = useId()
  const [team, setTeam] = useState(teams[0]?.id ?? '')
  const [name, setName] = useState('')
  const [error, setError] = useState<string>()
  const [busy, setBusy] = useState(false)

  async function submit(event: React.FormEvent) {
    event.preventDefault()
    if (!name.trim()) return setError('Give it a name.')
    setBusy(true)
    setError(undefined)
    const made = await apiFetch(`/teams/${team}/projects`, ProjectSchema, { method: 'POST', body: { name: name.trim() } })
    if (!made.ok) {
      setBusy(false)
      return setError(made.message)
    }
    router.push(`/projects/${made.data.id}`)
    router.refresh()
  }

  return (
    <Dialog>
      <DialogTrigger asChild>
        <Button variant={size ? 'default' : 'outline'} size={size}>
          <Plus aria-hidden /> New project
        </Button>
      </DialogTrigger>
      <DialogContent className="p-5">
        <DialogTitle>New project</DialogTitle>
        <DialogDescription>One application, with everything it needs. The repository comes next.</DialogDescription>
        <form id={form} onSubmit={submit} noValidate className="space-y-4">
          {teams.length > 1 ? (
            <Field label="Team">
              {(control) => (
                <Select {...control} value={team} onChange={(event) => setTeam(event.target.value)}>
                  {teams.map((one) => (
                    <option key={one.id} value={one.id}>
                      {one.name}
                    </option>
                  ))}
                </Select>
              )}
            </Field>
          ) : null}
          <Field label="Project name" error={error}>
            {(control) => (
              <Input
                {...control}
                value={name}
                onChange={(event) => setName(event.target.value)}
                maxLength={255}
                autoComplete="off"
              />
            )}
          </Field>
          <Button type="submit" disabled={busy} className="w-full">
            {busy ? 'Creating…' : 'Create project'}
          </Button>
        </form>
      </DialogContent>
    </Dialog>
  )
}

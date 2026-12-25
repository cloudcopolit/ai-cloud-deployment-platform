'use client'

import { useRouter } from 'next/navigation'
import { useEffect, useId, useState } from 'react'
import { Plus } from 'lucide-react'

import { useGo } from '@/components/app/link'
import { Field } from '@/components/app/field'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogTitle, DialogTrigger } from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Select } from '@/components/ui/select'
import { apiFetch } from '@/lib/api/client'
import { ClientSchema, ProjectSchema, type Client, type Team } from '@/lib/api/schemas'
import { useText } from '#text'

/** `teams`: those in which this person may make a project. */
export function NewProject({ teams, size }: { teams: Team[]; size?: 'lg' }) {
  const router = useRouter()
  const go = useGo()
  const t = useText()
  const form = useId()
  const [team, setTeam] = useState(teams[0]?.id ?? '')
  const [name, setName] = useState('')
  const [client, setClient] = useState('')
  const [error, setError] = useState<string>()
  const [busy, setBusy] = useState(false)

  async function submit(event: React.FormEvent) {
    event.preventDefault()
    if (!name.trim()) return setError(t('Give it a name.'))
    setBusy(true)
    setError(undefined)
    const made = await apiFetch(`/teams/${team}/projects`, ProjectSchema, {
      method: 'POST',
      body: { name: name.trim(), client_id: client || null }
    })
    if (!made.ok) {
      setBusy(false)
      return setError(t.known(made.message))
    }
    go(`/projects/${made.data.id}`)
    router.refresh()
  }

  return (
    <Dialog>
      <DialogTrigger asChild>
        <Button variant={size ? 'default' : 'outline'} size={size}>
          <Plus aria-hidden /> {t('New project')}
        </Button>
      </DialogTrigger>
      <DialogContent className="p-5">
        <DialogTitle>{t('New project')}</DialogTitle>
        <DialogDescription>{t('One application, with everything it needs. The repository comes next.')}</DialogDescription>
        <form id={form} onSubmit={submit} noValidate className="space-y-4">
          {teams.length > 1 ? (
            <Field label={t('Team')}>
              {(control) => (
                <Select
                  {...control}
                  value={team}
                  onChange={(event) => {
                    setTeam(event.target.value)
                    setClient('')
                  }}
                >
                  {teams.map((one) => (
                    <option key={one.id} value={one.id}>
                      {one.name}
                    </option>
                  ))}
                </Select>
              )}
            </Field>
          ) : null}
          <ForClient key={team} team={team} value={client} onChange={setClient} />
          <Field label={t('Project name')} error={error}>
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
            {busy ? t('Creating…') : t('Create project')}
          </Button>
        </form>
      </DialogContent>
    </Dialog>
  )
}

/** Asked only of a team that has clients. */
function ForClient({ team, value, onChange }: { team: string; value: string; onChange: (id: string) => void }) {
  const t = useText()
  const [clients, setClients] = useState<Client[]>([])
  useEffect(() => {
    const controller = new AbortController()
    apiFetch(`/teams/${team}/clients`, ClientSchema.array(), { signal: controller.signal })
      .then((answer) => setClients(answer.ok ? answer.data : []))
      .catch(() => undefined) // closed again
    return () => controller.abort()
  }, [team])
  if (!clients.length) return null
  return (
    <Field label={t('For')}>
      {(control) => (
        <Select {...control} value={value} onChange={(event) => onChange(event.target.value)}>
          <option value="">{t('Nobody in particular')}</option>
          {clients.map((one) => (
            <option key={one.id} value={one.id}>
              {one.name}
            </option>
          ))}
        </Select>
      )}
    </Field>
  )
}

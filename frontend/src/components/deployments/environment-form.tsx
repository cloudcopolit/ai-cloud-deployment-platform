'use client'

import { useEffect, useId, useState } from 'react'

import { Field } from '@/components/app/field'
import { ErrorState, Notice } from '@/components/app/states'
import { ConnectLinks, PlaceSelect } from '@/components/deployments/place-select'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Select } from '@/components/ui/select'
import { apiFetch } from '@/lib/api/client'
import type { ApiFailure } from '@/lib/api/result'
import { EnvironmentSchema, SizeSchema, type Environment, type EnvironmentSize, type Size } from '@/lib/api/schemas'
import { formatUsd } from '@/lib/format'
import { cn } from '@/lib/utils'
import { firstPlace, isServer, placeFields, type Places } from '@/lib/places'

const SIZE_COPY: Record<EnvironmentSize, { title: string; text: string; name: string }> = {
  development: { title: 'Development', text: 'Smallest size, no backups.', name: 'dev' },
  staging: { title: 'Staging', text: 'Like production, on a small scale.', name: 'staging' },
  production: {
    title: 'Production',
    text: 'Two copies, a standby database, daily backups, protected from deletion.',
    name: 'production'
  }
}

/** Create an environment: a size to start from, a name and where it runs. */
export function EnvironmentForm({
  projectId,
  places,
  taken,
  onCreated
}: {
  projectId: string
  places: Places
  taken: string[]
  onCreated: (environment: Environment) => void
}) {
  const id = useId()
  const [size, setSize] = useState<EnvironmentSize>('development')
  const [name, setName] = useState('')
  const [place, setPlace] = useState(firstPlace(places))
  const [chosen, setOpenTo] = useState<'me' | 'public' | null>(null)
  const [sizes, setSizes] = useState<Size[]>([])
  const [busy, setBusy] = useState(false)
  const [failure, setFailure] = useState<ApiFailure | null>(null)
  const account = places.accounts.find((a) => place === `aws:${a.id}`)
  const region = account?.default_region ?? 'us-east-1'
  const nowhere = !places.accounts.length && !places.servers.length
  const suggested = SIZE_COPY[size].name
  const openTo = chosen ?? (size === 'production' ? 'public' : 'me')
  const finalName = name || (taken.includes(suggested) ? '' : suggested)

  useEffect(() => {
    const controller = new AbortController()
    apiFetch(`/projects/${projectId}/environment-sizes?region=${encodeURIComponent(region)}`, SizeSchema.array(), {
      signal: controller.signal
    })
      .then((result) => setSizes(result.ok ? result.data : []))
      .catch(() => undefined) // left the page
    return () => controller.abort()
  }, [projectId, region])

  async function create(event: React.FormEvent) {
    event.preventDefault()
    setBusy(true)
    setFailure(null)
    const result = await apiFetch(`/projects/${projectId}/environments`, EnvironmentSchema, {
      method: 'POST',
      body: {
        name: finalName,
        size,
        ...placeFields(place),
        ...(openTo === 'me' ? { only_from_here: true } : { settings: { access: 'public' } })
      }
    })
    setBusy(false)
    if (!result.ok) return setFailure(result)
    setName('')
    onCreated(result.data)
  }

  return (
    <form onSubmit={(event) => void create(event)} className="space-y-4">
      <fieldset className="space-y-2">
        <legend className="text-sm font-medium">Size to start from</legend>
        <div className="grid gap-2 sm:grid-cols-3">
          {(Object.keys(SIZE_COPY) as EnvironmentSize[]).map((option) => {
            const price = sizes.find((s) => s.size === option)?.monthly_usd
            return (
              <label
                key={option}
                className={cn(
                  'cursor-pointer rounded-xl border p-3 text-sm has-focus-visible:ring-3 has-focus-visible:ring-ring/50',
                  size === option ? 'border-primary bg-secondary' : 'hover:bg-muted'
                )}
              >
                <span className="flex items-center gap-2 font-medium">
                  <input
                    type="radio"
                    className="size-4 accent-primary"
                    name={`${id}-size`}
                    checked={size === option}
                    onChange={() => setSize(option)}
                  />
                  {SIZE_COPY[option].title}
                </span>
                <span className="mt-1 block text-xs text-muted-foreground">{SIZE_COPY[option].text}</span>
                <span className="mt-2 block text-xs tabular-nums">
                  {isServer(place) || price === undefined ? ' ' : `about ${formatUsd(price)} a month to AWS`}
                </span>
              </label>
            )
          })}
        </div>
      </fieldset>
      <div className="grid gap-3 sm:grid-cols-3">
        <Field label="Name">
          {(control) => (
            <Input
              {...control}
              value={name}
              placeholder={suggested}
              required={!finalName}
              maxLength={20}
              pattern="[a-z][a-z0-9\-]{0,18}[a-z0-9]"
              title="Small letters, numbers and dashes, starting with a letter"
              onChange={(event) => setName(event.target.value)}
            />
          )}
        </Field>
        <Field label="Runs on">
          {(control) => <PlaceSelect {...control} value={place} places={places} empty="Choose later" onChange={setPlace} />}
        </Field>
        <Field label="Who can open it">
          {(control) => (
            <Select {...control} value={openTo} onChange={(event) => setOpenTo(event.target.value === 'me' ? 'me' : 'public')}>
              <option value="me">Only you, from where you are now</option>
              <option value="public">Everyone on the internet</option>
            </Select>
          )}
        </Field>
      </div>
      {nowhere ? (
        <Notice title="No place to run it yet">
          You can prepare the environment now. <ConnectLinks /> before the first deployment.
        </Notice>
      ) : null}
      {failure ? <ErrorState failure={failure} /> : null}
      <Button type="submit" disabled={busy || !finalName}>
        {busy ? 'Creating…' : 'Create environment'}
      </Button>
      <p className="text-xs text-muted-foreground">
        Nothing is created and nothing costs money until you deploy. Every value can be changed later.
      </p>
    </form>
  )
}

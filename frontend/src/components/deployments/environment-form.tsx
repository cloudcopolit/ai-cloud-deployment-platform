'use client'

import { zodResolver } from '@hookform/resolvers/zod'
import { useState } from 'react'
import { useForm, useWatch } from 'react-hook-form'
import { z } from 'zod'

import { Field } from '@/components/app/field'
import { Rolling } from '@/components/app/rolling'
import { ErrorState, Notice } from '@/components/app/states'
import { ConnectLinks, PlaceSelect } from '@/components/deployments/place-select'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Select } from '@/components/ui/select'
import { apiFetch } from '@/lib/api/client'
import type { ApiFailure } from '@/lib/api/result'
import { EnvironmentSchema, SizeSchema, type Environment, type EnvironmentSize } from '@/lib/api/schemas'
import { environmentName } from '@/lib/deployments/rules'
import { useLive } from '@/lib/query/use-live'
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

const SIZES = Object.keys(SIZE_COPY) as [EnvironmentSize, ...EnvironmentSize[]]

const rules = (taken: string[]) =>
  z
    .object({ size: z.enum(SIZES), name: z.string(), place: z.string(), openTo: z.enum(['', 'me', 'public']) })
    .superRefine(({ size, name }, context) => {
      const wrong = environmentName(taken, SIZE_COPY[size].name).safeParse(name).error?.issues[0]
      if (wrong) context.addIssue({ code: 'custom', message: wrong.message, path: ['name'] })
    })
type Values = z.infer<ReturnType<typeof rules>>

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
  const form = useForm<Values>({
    resolver: zodResolver(rules(taken)),
    defaultValues: { size: 'development', name: '', place: firstPlace(places), openTo: '' },
    mode: 'onTouched'
  })
  const { errors, isSubmitting: busy } = form.formState
  const [size, place, chosen] = useWatch({ control: form.control, name: ['size', 'place', 'openTo'] })
  const [failure, setFailure] = useState<ApiFailure | null>(null)
  const account = places.accounts.find((a) => place === `aws:${a.id}`)
  const region = account?.default_region ?? 'us-east-1'
  const nowhere = !places.accounts.length && !places.servers.length
  const suggested = SIZE_COPY[size].name
  const openTo = chosen || (size === 'production' ? 'public' : 'me')
  const { data: sizes = [] } = useLive({
    path: `/projects/${projectId}/environment-sizes?region=${encodeURIComponent(region)}`,
    schema: SizeSchema.array(),
    keep: true
  })

  const create = form.handleSubmit(async ({ name }) => {
    setFailure(null)
    const result = await apiFetch(`/projects/${projectId}/environments`, EnvironmentSchema, {
      method: 'POST',
      body: {
        name: name || suggested,
        size,
        ...placeFields(place),
        ...(openTo === 'me' ? { only_from_here: true } : { settings: { access: 'public' } })
      }
    })
    if (!result.ok) return setFailure(result)
    form.resetField('name')
    onCreated(result.data)
  })

  return (
    <form noValidate onSubmit={(event) => void create(event)} className="space-y-4">
      <fieldset className="space-y-2">
        <legend className="text-sm font-medium">Size to start from</legend>
        <div className="grid gap-2 sm:grid-cols-3">
          {SIZES.map((option) => {
            const price = sizes.find((s) => s.size === option)?.monthly_usd
            return (
              <label
                key={option}
                className={cn(
                  'cursor-pointer rounded-xl border p-3 text-sm has-focus-visible:ring-3 has-focus-visible:ring-ring/50',
                  size === option ? 'border-info bg-secondary' : 'hover:bg-muted'
                )}
              >
                <span className="flex items-center gap-2 font-medium">
                  <input type="radio" className="size-4 accent-info" value={option} {...form.register('size')} />
                  {SIZE_COPY[option].title}
                </span>
                <span className="mt-1 block text-xs text-muted-foreground">{SIZE_COPY[option].text}</span>
                <span className="mt-2 block text-xs tabular-nums">
                  {isServer(place) || price === undefined ? (
                    ' '
                  ) : (
                    <>
                      about <Rolling value={price} format={{ style: 'currency', currency: 'USD' }} /> a month to AWS
                    </>
                  )}
                </span>
              </label>
            )
          })}
        </div>
      </fieldset>
      <div className="grid gap-3 sm:grid-cols-3">
        <Field label="Name" error={errors.name?.message}>
          {(control) => <Input {...control} autoCapitalize="none" placeholder={suggested} {...form.register('name')} />}
        </Field>
        <Field label="Runs on">
          {(control) => (
            <PlaceSelect
              {...control}
              value={place}
              places={places}
              empty="Choose later"
              onChange={(value) => form.setValue('place', value)}
            />
          )}
        </Field>
        <Field label="Who can open it">
          {(control) => (
            <Select {...control} {...form.register('openTo')} value={openTo}>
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
      <Button type="submit" disabled={busy}>
        {busy ? 'Creating…' : 'Create environment'}
      </Button>
      <p className="text-xs text-muted-foreground">
        Nothing is created and nothing costs money until you deploy. Every value can be changed later.
      </p>
    </form>
  )
}

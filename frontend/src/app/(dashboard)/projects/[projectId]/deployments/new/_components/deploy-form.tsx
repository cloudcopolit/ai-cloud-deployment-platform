'use client'

import Link from 'next/link'
import { useRouter } from 'next/navigation'
import { zodResolver } from '@hookform/resolvers/zod'
import { useState } from 'react'
import { useForm, useWatch } from 'react-hook-form'
import { Sparkles } from 'lucide-react'
import { z } from 'zod'

import { Disclosure } from '@/components/app/disclosure'
import { CheckboxField, Field } from '@/components/app/field'
import { ErrorState, Notice } from '@/components/app/states'
import { EnvironmentBadge } from '@/components/deployments/badges'
import { EnvironmentForm } from '@/components/deployments/environment-form'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { apiFetch } from '@/lib/api/client'
import type { ApiFailure } from '@/lib/api/result'
import { DeploymentSchema, VariablesSchema, type Environment } from '@/lib/api/schemas'
import { hasReason, knownValues, type NewValue } from '@/lib/deployments/helpers'
import { pinnedImage } from '@/lib/deployments/rules'
import { cn } from '@/lib/utils'
import type { Places } from '@/lib/places'

/** Where each problem the API can report is solved. */
const FIX: Record<string, { tab: string; label: string }> = {
  MISSING_VARIABLES: { tab: 'variables', label: 'Add the variables' },
  NO_ALLOWED_ADDRESSES: { tab: 'settings', label: 'Choose who can open it' },
  NO_PLACE: { tab: 'settings', label: 'Choose where it runs' }
}

const Rules = z.object({ environmentId: z.string().min(1), image: pinnedImage, allowMissing: z.boolean() })

function Reasons({ failure, environmentHref }: { failure: ApiFailure; environmentHref: string }) {
  if (!failure.details) return <ErrorState failure={failure} />
  return (
    <Notice tone="warning" title="Before this can be deployed">
      <ul className="mt-1 space-y-2">
        {failure.details.map((reason) => {
          const fix = reason.code ? FIX[reason.code] : undefined
          return (
            <li key={reason.message}>
              {reason.message}{' '}
              {fix ? (
                <Link
                  href={`${environmentHref}?tab=${fix.tab}`}
                  className="font-medium text-foreground underline underline-offset-4"
                >
                  {fix.label}
                </Link>
              ) : null}
            </li>
          )
        })}
      </ul>
    </Notice>
  )
}

export function DeployForm({
  projectId,
  versionId,
  environments: known,
  places,
  chosen
}: {
  projectId: string
  versionId: string
  environments: Environment[]
  places: Places
  /** the environment somebody came from */
  chosen?: string
}) {
  const router = useRouter()
  const [environments, setEnvironments] = useState(known)
  const form = useForm({
    resolver: zodResolver(Rules),
    defaultValues: {
      environmentId: (known.find((one) => one.id === chosen) ?? known[0])?.id ?? '',
      image: '',
      allowMissing: false
    }
  })
  const [environmentId, allowMissing] = useWatch({ control: form.control, name: ['environmentId', 'allowMissing'] })
  const [creating, setCreating] = useState(false)
  const [busy, setBusy] = useState(false)
  const [failure, setFailure] = useState<ApiFailure | null>(null)
  // of the missing variables, those CloudPilot can fill in by itself
  const [fillable, setFillable] = useState<NewValue[]>([])

  const onServer = Boolean(environments.find((e) => e.id === environmentId)?.server_id)

  function choose(environment: string) {
    form.setValue('environmentId', environment)
    form.setValue('allowMissing', false)
    setFailure(null)
    setFillable([])
  }

  async function fillIn() {
    setBusy(true)
    const saved = await apiFetch(`/environments/${environmentId}/variables`, VariablesSchema, {
      method: 'PUT',
      body: { set: fillable }
    })
    setBusy(false)
    if (!saved.ok) return setFailure(saved)
    setFillable([])
    await start()
  }

  const start = form.handleSubmit(async ({ image }) => {
    setBusy(true)
    setFailure(null)
    const result = await apiFetch(`/projects/${projectId}/deployments`, DeploymentSchema, {
      method: 'POST',
      body: {
        environment_id: environmentId,
        architecture_version_id: versionId,
        source: image && !onServer ? { type: 'image', image_uri: image } : { type: 'repository' },
        allow_missing_variables: allowMissing
      }
    })
    if (!result.ok) {
      setBusy(false)
      setFailure(result)
      if (hasReason(result, 'MISSING_VARIABLES')) {
        const known = await apiFetch(`/environments/${environmentId}/variables`, VariablesSchema)
        setFillable(known.ok ? knownValues(known.data) : [])
      }
      return
    }
    router.push(`/projects/${projectId}/deployments/${result.data.id}`)
  })

  if (!environments.length || creating) {
    return (
      <div className="space-y-4">
        <div>
          <h2 className="text-lg font-semibold">{creating ? 'New environment' : 'Where should it run?'}</h2>
          <p className="text-sm text-muted-foreground">
            An environment is one running copy with its own address, database, variables and price.
          </p>
        </div>
        <EnvironmentForm
          projectId={projectId}
          places={places}
          taken={environments.map((e) => e.name)}
          onCreated={(created) => {
            setEnvironments((all) => [...all, created])
            choose(created.id)
            setCreating(false)
          }}
        />
      </div>
    )
  }

  return (
    <form noValidate onSubmit={(event) => void start(event)} className="space-y-5">
      <fieldset className="space-y-2">
        <legend className="text-sm font-medium">Environment</legend>
        <div className="grid gap-2 sm:grid-cols-2">
          {environments.map((e) => (
            <label
              key={e.id}
              className={cn(
                'cursor-pointer rounded-xl border p-3 text-sm has-focus-visible:ring-3 has-focus-visible:ring-ring/50',
                environmentId === e.id ? 'border-info bg-secondary' : 'hover:bg-muted'
              )}
            >
              <span className="flex items-center gap-2 font-medium">
                <input
                  type="radio"
                  className="size-4 accent-info"
                  value={e.id}
                  {...form.register('environmentId', { onChange: () => choose(e.id) })}
                />
                <EnvironmentBadge name={e.name} size={e.size} />
              </span>
              <span className="mt-1 block text-xs text-muted-foreground">
                {e.server_id ? 'your server' : e.aws_account_id ? 'your AWS account' : 'no place yet'},{' '}
                {e.settings.access === 'public' ? 'open to everybody' : 'only listed addresses'},{' '}
                {e.url ? 'running' : 'not running'}
              </span>
            </label>
          ))}
        </div>
        <Button type="button" variant="link" size="sm" className="px-0" onClick={() => setCreating(true)}>
          New environment
        </Button>
      </fieldset>

      {onServer ? null : (
        <Disclosure title="Use an image I built myself">
          <Field
            label="Image, pinned by digest"
            error={form.formState.errors.image?.message}
            hint="It has to be in the registry of this environment's AWS account. Leave this empty to let CloudPilot build the analyzed commit there."
          >
            {(control) => (
              <Input
                {...control}
                placeholder="123456789012.dkr.ecr.eu-west-1.amazonaws.com/app@sha256:…"
                className="font-mono text-xs"
                {...form.register('image')}
              />
            )}
          </Field>
        </Disclosure>
      )}

      {failure ? <Reasons failure={failure} environmentHref={`/projects/${projectId}/environments/${environmentId}`} /> : null}
      {fillable.length ? (
        <Button type="button" variant="outline" disabled={busy} onClick={() => void fillIn()}>
          <Sparkles aria-hidden /> Fill in {fillable.map((one) => one.name).join(', ')} and go on
        </Button>
      ) : null}
      {hasReason(failure, 'MISSING_VARIABLES') || allowMissing ? (
        <CheckboxField {...form.register('allowMissing')}>
          Deploy without these variables; the application does not need them.
        </CheckboxField>
      ) : null}

      <div className="space-y-2">
        <Button type="submit" size="lg" disabled={busy || !environmentId}>
          {busy ? 'Starting…' : 'Build and plan'}
        </Button>
        <p className="text-xs text-muted-foreground">
          {onServer
            ? 'CloudPilot checks the server and shows the exact changes. After your approval the server builds the image and starts it.'
            : 'CloudPilot builds the image in your account and shows the exact changes and price. Nothing is deployed until you approve them.'}
        </p>
      </div>
    </form>
  )
}

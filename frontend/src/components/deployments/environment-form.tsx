'use client'

import Link from 'next/link'
import { useEffect, useId, useState } from 'react'

import { ErrorState, Notice } from '@/components/app/states'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Select } from '@/components/ui/select'
import { apiFetch } from '@/lib/api/client'
import type { ApiFailure } from '@/lib/api/result'
import {
  EnvironmentSchema,
  SizeSchema,
  type AwsAccount,
  type Environment,
  type EnvironmentSize,
  type Size
} from '@/lib/api/schemas'
import { formatUsd } from '@/lib/format'
import { cn } from '@/lib/utils'

const SIZE_COPY: Record<EnvironmentSize, { title: string; text: string; name: string }> = {
  development: { title: 'Development', text: 'Smallest size, no backups.', name: 'dev' },
  staging: { title: 'Staging', text: 'Like production, on a small scale.', name: 'staging' },
  production: {
    title: 'Production',
    text: 'Two copies, a standby database, daily backups, protected from deletion.',
    name: 'production'
  }
}

/** Create an environment: a size to start from, a name and an AWS account. */
export function EnvironmentForm({
  projectId,
  accounts,
  taken,
  onCreated
}: {
  projectId: string
  accounts: AwsAccount[]
  taken: string[]
  onCreated: (environment: Environment) => void
}) {
  const id = useId()
  const [size, setSize] = useState<EnvironmentSize>('development')
  const [name, setName] = useState('')
  const [accountId, setAccountId] = useState(accounts[0]?.id ?? '')
  const [sizes, setSizes] = useState<Size[]>([])
  const [busy, setBusy] = useState(false)
  const [failure, setFailure] = useState<ApiFailure | null>(null)
  const region = accounts.find((a) => a.id === accountId)?.default_region ?? 'us-east-1'
  const suggested = SIZE_COPY[size].name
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
      body: { name: finalName, size, aws_account_id: accountId || null }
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
                  size === option ? 'border-primary bg-primary/5' : 'hover:bg-muted/40'
                )}
              >
                <span className="flex items-center gap-2 font-medium">
                  <input
                    type="radio"
                    name={`${id}-size`}
                    checked={size === option}
                    onChange={() => setSize(option)}
                  />
                  {SIZE_COPY[option].title}
                </span>
                <span className="mt-1 block text-xs text-muted-foreground">{SIZE_COPY[option].text}</span>
                <span className="mt-2 block font-mono text-xs">
                  {price === undefined ? ' ' : `about ${formatUsd(price)} a month to AWS`}
                </span>
              </label>
            )
          })}
        </div>
      </fieldset>
      <div className="grid gap-3 sm:grid-cols-2">
        <div className="space-y-1.5">
          <Label htmlFor={`${id}-name`}>Name</Label>
          <Input
            id={`${id}-name`}
            value={name}
            placeholder={suggested}
            required={!finalName}
            maxLength={20}
            pattern="[a-z][a-z0-9\-]{0,18}[a-z0-9]"
            title="Small letters, numbers and dashes, starting with a letter"
            onChange={(event) => setName(event.target.value)}
          />
        </div>
        <div className="space-y-1.5">
          <Label htmlFor={`${id}-account`}>AWS account</Label>
          <Select id={`${id}-account`} value={accountId} onChange={(event) => setAccountId(event.target.value)}>
            {accounts.map((a) => (
              <option key={a.id} value={a.id}>
                {a.aws_account_id} · {a.default_region}
              </option>
            ))}
            <option value="">Choose later</option>
          </Select>
        </div>
      </div>
      {accounts.length ? null : (
        <Notice title="No AWS account is connected yet">
          You can prepare the environment now.{' '}
          <Link href="/aws" className="underline underline-offset-4">
            Connect your AWS account
          </Link>{' '}
          before the first deployment.
        </Notice>
      )}
      {failure ? <ErrorState failure={failure} /> : null}
      <Button type="submit" size="lg" disabled={busy || !finalName}>
        {busy ? 'Creating…' : 'Create environment'}
      </Button>
      <p className="text-xs text-muted-foreground">
        Nothing is created in AWS and nothing costs money until you deploy. Every value can be changed later.
      </p>
    </form>
  )
}

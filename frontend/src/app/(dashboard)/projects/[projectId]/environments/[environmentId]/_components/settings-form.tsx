'use client'

import Link from 'next/link'
import { useRouter } from 'next/navigation'
import { useEffect, useId, useState } from 'react'

import { ErrorState } from '@/components/app/states'
import { Panel } from '@/components/deployments/panel'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Select } from '@/components/ui/select'
import { apiFetch } from '@/lib/api/client'
import type { ApiFailure } from '@/lib/api/result'
import {
  EnvironmentSchema,
  EstimateSchema,
  type AwsAccount,
  type Environment,
  type EnvironmentSettings,
  type Estimate
} from '@/lib/api/schemas'
import { parseCidrs } from '@/lib/deployments/helpers'
import { DATABASE_CLASSES, FARGATE, LOG_DAYS, memoryFor } from '@/lib/deployments/sizes'
import { formatUsd } from '@/lib/format'

function Field({ label, hint, children }: { label: string; hint?: string; children: (id: string) => React.ReactNode }) {
  const id = useId()
  return (
    <div className="space-y-1.5">
      <Label htmlFor={id}>{label}</Label>
      {children(id)}
      {hint ? <p className="text-xs text-muted-foreground">{hint}</p> : null}
    </div>
  )
}

function NumberField({
  label,
  hint,
  value,
  min,
  max,
  disabled,
  onChange
}: {
  label: string
  hint?: string
  value: number
  min: number
  max: number
  disabled: boolean
  onChange: (value: number) => void
}) {
  return (
    <Field label={label} hint={hint}>
      {(id) => (
        <Input
          id={id}
          type="number"
          required
          min={min}
          max={max}
          value={Number.isNaN(value) ? '' : value}
          disabled={disabled}
          onChange={(event) => onChange(event.target.valueAsNumber)}
        />
      )}
    </Field>
  )
}

function Option({
  title,
  text,
  checked,
  disabled,
  onChange
}: {
  title: string
  text: string
  checked: boolean
  disabled: boolean
  onChange: (value: boolean) => void
}) {
  return (
    <label className="flex items-start gap-2 text-sm">
      <input
        type="checkbox"
        className="mt-1"
        checked={checked}
        disabled={disabled}
        onChange={(event) => onChange(event.target.checked)}
      />
      <span>
        {title}
        <span className="block text-xs text-muted-foreground">{text}</span>
      </span>
    </label>
  )
}

const PART: Record<string, string> = {
  service: 'Application',
  network: 'Public addresses',
  balancer: 'Load balancer',
  cdn: 'CloudFront (free tier)',
  logs: 'Logs',
  registry: 'Images',
  database: 'Database',
  secrets: 'Secrets'
}

/** The price of what is on the form now, before it is saved. */
function useEstimate(environmentId: string, settings: EnvironmentSettings): Estimate | null {
  const [estimate, setEstimate] = useState<Estimate | null>(null)
  const body = JSON.stringify({ settings })
  useEffect(() => {
    const controller = new AbortController()
    const timer = setTimeout(() => {
      apiFetch(`/environments/${environmentId}/estimate`, EstimateSchema, {
        method: 'POST',
        body: JSON.parse(body),
        headers: { 'Content-Type': 'application/json' },
        signal: controller.signal
      })
        .then((result) => setEstimate(result.ok ? result.data : null))
        .catch(() => undefined) // a newer change replaced this one
    }, 400)
    return () => {
      clearTimeout(timer)
      controller.abort()
    }
  }, [environmentId, body])
  return estimate
}

export function SettingsForm({
  environment: e,
  accounts,
  canAdmin,
  isOwner
}: {
  environment: Environment
  accounts: AwsAccount[]
  canAdmin: boolean
  isOwner: boolean
}) {
  const router = useRouter()
  const [s, setS] = useState<EnvironmentSettings>(e.settings)
  const [cidrs, setCidrs] = useState(e.settings.allowed_cidrs.join(', '))
  const [ports, setPorts] = useState(e.settings.egress_ports.join(', '))
  const [busy, setBusy] = useState(false)
  const [failure, setFailure] = useState<ApiFailure | null>(null)
  const settings: EnvironmentSettings = {
    ...s,
    allowed_cidrs: parseCidrs(cidrs),
    egress_ports: ports.split(/[\s,]+/).filter(Boolean).map(Number)
  }
  const estimate = useEstimate(e.id, settings)
  const disabled = !canAdmin || busy
  const set = (change: Partial<EnvironmentSettings>) => setS((old) => ({ ...old, ...change }))
  const setDatabase = (change: Partial<EnvironmentSettings['database']>) =>
    setS((old) => ({ ...old, database: { ...old.database, ...change } }))

  async function patch(body: unknown) {
    setBusy(true)
    setFailure(null)
    const result = await apiFetch(`/environments/${e.id}`, EnvironmentSchema, { method: 'PATCH', body })
    setBusy(false)
    if (!result.ok) return setFailure(result)
    router.refresh()
  }

  return (
    <form
      className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_20rem]"
      onSubmit={(event) => {
        event.preventDefault()
        void patch({ settings })
      }}
    >
      <div className="space-y-6">
        {e.has_infrastructure ? null : (
          <Panel title="Where it runs">
            <Field label="AWS account">
              {(id) => (
                <Select
                  id={id}
                  value={e.aws_account_id ?? ''}
                  disabled={disabled}
                  onChange={(event) => void patch({ aws_account_id: event.target.value })}
                >
                  {e.aws_account_id === null ? <option value="">Not chosen yet</option> : null}
                  {accounts.map((a) => (
                    <option key={a.id} value={a.id}>
                      {a.aws_account_id} · {a.default_region}
                    </option>
                  ))}
                </Select>
              )}
            </Field>
            {accounts.length ? null : (
              <p className="text-sm text-muted-foreground">
                No verified account yet.{' '}
                <Link href="/aws" className="underline underline-offset-4">
                  Connect your AWS account
                </Link>
                .
              </p>
            )}
          </Panel>
        )}

        <Panel title="Who can open it">
          <div role="radiogroup" aria-label="Who can open it" className="space-y-2 text-sm">
            {(
              [
                ['private', 'Only the addresses on this list'],
                ['public', 'Everyone on the internet']
              ] as const
            ).map(([value, text]) => (
              <label key={value} className="flex items-center gap-2">
                <input
                  type="radio"
                  name="access"
                  checked={s.access === value}
                  disabled={disabled}
                  onChange={() => set({ access: value })}
                />
                {text}
              </label>
            ))}
          </div>
          {s.access === 'private' ? (
            <Field label="Addresses" hint="IPv4 addresses or ranges, separated by commas. Search the web for “my IP” to find yours.">
              {(id) => (
                <Input
                  id={id}
                  className="font-mono"
                  placeholder="203.0.113.7, 198.51.100.0/24"
                  value={cidrs}
                  disabled={disabled}
                  onChange={(event) => setCidrs(event.target.value)}
                />
              )}
            </Field>
          ) : null}
        </Panel>

        <Panel title="Application" description="Each copy has its own processor and memory. More copies start by themselves under load and stop when it is over.">
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Processor of one copy">
              {(id) => (
                <Select
                  id={id}
                  value={s.cpu}
                  disabled={disabled}
                  onChange={(event) => {
                    const cpu = Number(event.target.value)
                    set({ cpu, memory: memoryFor(cpu, s.memory) })
                  }}
                >
                  {Object.keys(FARGATE).map((cpu) => (
                    <option key={cpu} value={cpu}>
                      {Number(cpu) / 1024} vCPU
                    </option>
                  ))}
                </Select>
              )}
            </Field>
            <Field label="Memory of one copy">
              {(id) => (
                <Select
                  id={id}
                  value={s.memory}
                  disabled={disabled}
                  onChange={(event) => set({ memory: Number(event.target.value) })}
                >
                  {(FARGATE[s.cpu] ?? [s.memory]).map((memory) => (
                    <option key={memory} value={memory}>
                      {memory / 1024} GB
                    </option>
                  ))}
                </Select>
              )}
            </Field>
            <NumberField
              label="Copies that always run"
              hint="Two or more keep the application up while one is replaced."
              value={s.min_tasks}
              min={1}
              max={20}
              disabled={disabled}
              onChange={(min_tasks) => set({ min_tasks, max_tasks: Math.max(min_tasks || 1, s.max_tasks) })}
            />
            <NumberField
              label="Most copies under load"
              value={s.max_tasks}
              min={s.min_tasks || 1}
              max={50}
              disabled={disabled}
              onChange={(max_tasks) => set({ max_tasks })}
            />
            <Field label="Keep logs for">
              {(id) => (
                <Select
                  id={id}
                  value={s.log_days}
                  disabled={disabled}
                  onChange={(event) => set({ log_days: Number(event.target.value) })}
                >
                  {LOG_DAYS.map((days) => (
                    <option key={days} value={days}>
                      {days} day{days === 1 ? '' : 's'}
                    </option>
                  ))}
                </Select>
              )}
            </Field>
            <Field label="Extra outgoing ports" hint="HTTPS (443) is always open. For example 587 for mail.">
              {(id) => (
                <Input
                  id={id}
                  className="font-mono"
                  inputMode="numeric"
                  value={ports}
                  disabled={disabled}
                  onChange={(event) => setPorts(event.target.value)}
                />
              )}
            </Field>
          </div>
        </Panel>

        <Panel title="Database" description="Used when the code needs PostgreSQL or MySQL.">
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Size">
              {(id) => (
                <Select
                  id={id}
                  value={s.database.instance_class}
                  disabled={disabled}
                  onChange={(event) => setDatabase({ instance_class: event.target.value })}
                >
                  {DATABASE_CLASSES.map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.label}
                    </option>
                  ))}
                </Select>
              )}
            </Field>
            <NumberField
              label="Backups kept for (days)"
              hint="0 turns backups off."
              value={s.database.backup_days}
              min={0}
              max={35}
              disabled={disabled}
              onChange={(backup_days) => setDatabase({ backup_days })}
            />
            <NumberField
              label="Storage (GB)"
              hint="Storage can grow later, never shrink."
              value={s.database.storage_gb}
              min={20}
              max={1000}
              disabled={disabled}
              onChange={(storage_gb) => setDatabase({ storage_gb })}
            />
            <NumberField
              label="Grow by itself up to (GB)"
              value={s.database.max_storage_gb}
              min={20}
              max={4000}
              disabled={disabled}
              onChange={(max_storage_gb) => setDatabase({ max_storage_gb })}
            />
          </div>
          <div className="space-y-3 pt-1">
            <Option
              title="Standby copy in another data center"
              text="Takes over by itself when the first one fails. Doubles the price of the database."
              checked={s.database.multi_az}
              disabled={disabled}
              onChange={(multi_az) => setDatabase({ multi_az })}
            />
            <Option
              title="Final snapshot"
              text="Keeps a last copy of the data when the environment is destroyed."
              checked={s.database.final_snapshot}
              disabled={disabled}
              onChange={(final_snapshot) => setDatabase({ final_snapshot })}
            />
            <Option
              title="Encrypted connections only"
              text="Refuses connections without TLS. The application has to use TLS for its database."
              checked={s.database.require_tls}
              disabled={disabled}
              onChange={(require_tls) => setDatabase({ require_tls })}
            />
          </div>
        </Panel>
      </div>

      <div className="space-y-6 xl:sticky xl:top-6 xl:self-start">
        <Panel title="Price of these settings">
          <p aria-live="polite" className="font-display text-3xl font-semibold">
            {estimate ? formatUsd(estimate.monthly_usd) : '—'}
            <span className="text-sm font-normal text-muted-foreground"> a month to AWS</span>
          </p>
          {estimate ? (
            <ul className="space-y-1 text-sm">
              {estimate.lines.map((line) => (
                <li key={line.part} className="flex justify-between gap-3" title={line.basis}>
                  <span className="text-muted-foreground">{PART[line.part] ?? line.part}</span>
                  <span className="font-mono text-xs">{formatUsd(line.monthly_usd)}</span>
                </li>
              ))}
            </ul>
          ) : null}
          <NumberField
            label="Budget (USD a month)"
            hint="A plan that costs more is blocked before anybody can approve it."
            value={s.monthly_budget_usd}
            min={1}
            max={10000}
            disabled={disabled}
            onChange={(monthly_budget_usd) => set({ monthly_budget_usd })}
          />
          {failure ? <ErrorState failure={failure} /> : null}
          {failure?.details ? (
            <ul className="list-disc space-y-1 pl-5 text-sm text-destructive">
              {failure.details.map((d) => (
                <li key={`${d.setting}-${d.message}`}>{d.message}</li>
              ))}
            </ul>
          ) : null}
          {canAdmin ? (
            <>
              <Button type="submit" size="lg" className="w-full" disabled={busy}>
                {busy ? 'Saving…' : 'Save settings'}
              </Button>
              <p className="text-xs text-muted-foreground">
                Saving changes nothing in AWS. The next deployment shows the exact plan and price for approval.
              </p>
            </>
          ) : null}
        </Panel>
        {canAdmin ? (
          <Panel
            title="Protection"
            description={
              e.protected
                ? 'Nobody can destroy this environment. Only an owner can lift this.'
                : 'Protect the environment from being destroyed by mistake.'
            }
          >
            <Button
              type="button"
              variant="outline"
              disabled={busy || (e.protected && !isOwner)}
              onClick={() => void patch({ protected: !e.protected })}
            >
              {e.protected ? 'Lift the protection' : 'Protect this environment'}
            </Button>
          </Panel>
        ) : null}
      </div>
    </form>
  )
}

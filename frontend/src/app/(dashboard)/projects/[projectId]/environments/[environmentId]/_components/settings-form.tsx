'use client'

import Link from 'next/link'
import { useRouter } from 'next/navigation'
import { useState } from 'react'

import { ErrorState } from '@/components/app/states'
import { Panel } from '@/components/deployments/panel'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Select } from '@/components/ui/select'
import { apiFetch } from '@/lib/api/client'
import type { ApiFailure } from '@/lib/api/result'
import {
  EnvironmentSchema,
  type AwsAccount,
  type Environment,
  type EnvironmentSettings,
  type Estimate
} from '@/lib/api/schemas'
import { parseCidrs } from '@/lib/deployments/helpers'
import { LOG_DAYS, serviceChanges } from '@/lib/deployments/sizes'
import { formatUsd } from '@/lib/format'
import { CachePanel, DatabasePanel } from './data-panels'
import { Field, NumberField, Option } from './fields'
import { ServicesPanel } from './services-panel'
import { useEstimate } from './use-estimate'

/** Lines of the price that are not a service of the project. */
const PART: Record<string, string> = {
  network: 'Public addresses',
  balancer: 'Load balancer',
  cdn: 'CloudFront (free tier)',
  site: 'Files of the site',
  logs: 'Logs',
  registry: 'Images',
  database: 'Database',
  cache: 'Cache',
  secrets: 'Secrets'
}

export function SettingsForm({
  environment: e,
  estimate: saved,
  accounts,
  canAdmin,
  isOwner
}: {
  environment: Environment
  /** what the project's code needs here; null when the API did not answer */
  estimate: Estimate | null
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
  const settings = {
    ...s,
    services: serviceChanges(e.settings.services, s.services),
    allowed_cidrs: parseCidrs(cidrs),
    egress_ports: ports.split(/[\s,]+/).filter(Boolean).map(Number)
  }
  const estimate = useEstimate(e.id, saved, settings)
  const disabled = !canAdmin || busy
  const runsCode = !estimate?.site || estimate.services.length > 0
  const set = (change: Partial<EnvironmentSettings>) => setS((old) => ({ ...old, ...change }))
  const setDatabase = (change: Partial<EnvironmentSettings['database']>) =>
    setS((old) => ({ ...old, database: { ...old.database, ...change } }))
  const setCache = (change: Partial<EnvironmentSettings['cache']>) =>
    setS((old) => ({ ...old, cache: { ...old.cache, ...change } }))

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

        {runsCode ? (
          <ServicesPanel
            size={s}
            services={estimate?.services ?? []}
            own={s.services}
            disabled={disabled}
            onSize={set}
            onOwn={(services) => set({ services })}
          />
        ) : null}

        {runsCode ? (
          <Panel title="Logs and outgoing connections">
            <div className="grid gap-4 sm:grid-cols-2">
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
        ) : null}

        {estimate?.database === null ? null : (
          <DatabasePanel value={s.database} disabled={disabled} onChange={setDatabase} />
        )}
        {estimate?.cache ? <CachePanel value={s.cache} disabled={disabled} onChange={setCache} /> : null}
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
          <Panel title="People" description="Both count at once, without a deployment.">
            <Option
              title="Two people for every deployment"
              text="Whoever asks for a deployment cannot approve it. Only an owner can switch this off."
              checked={e.four_eyes}
              disabled={busy || (e.four_eyes && !isOwner)}
              onChange={(four_eyes) => void patch({ four_eyes })}
            />
            <Option
              title="Restrict this environment"
              text="Variables and logs only for admins, and for people with a role in this environment."
              checked={e.restricted}
              disabled={busy}
              onChange={(restricted) => void patch({ restricted })}
            />
          </Panel>
        ) : null}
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

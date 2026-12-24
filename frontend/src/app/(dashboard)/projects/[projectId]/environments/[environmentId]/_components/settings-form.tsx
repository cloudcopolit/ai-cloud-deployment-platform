'use client'

import { zodResolver } from '@hookform/resolvers/zod'
import { useRouter } from 'next/navigation'
import { useState } from 'react'
import { useForm, useWatch } from 'react-hook-form'
import { z } from 'zod'

import { ConfirmAction } from '@/components/app/confirm-action'
import { Field, NumberField, Option } from '@/components/app/field'
import { Rolling } from '@/components/app/rolling'
import { SaveBar } from '@/components/app/save-bar'
import { ErrorState } from '@/components/app/states'
import { Panel } from '@/components/deployments/panel'
import { ConnectLinks, PlaceSelect } from '@/components/deployments/place-select'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Select } from '@/components/ui/select'
import { apiFetch } from '@/lib/api/client'
import type { ApiFailure } from '@/lib/api/result'
import { EnvironmentSchema, type Environment, type EnvironmentSettings, type Estimate } from '@/lib/api/schemas'
import { parseCidrs } from '@/lib/deployments/helpers'
import { addressList, portList, portsOf } from '@/lib/deployments/rules'
import { changedNames } from '@/lib/deployments/setting-names'
import { LOG_DAYS, serviceChanges } from '@/lib/deployments/sizes'
import { formatMemory, formatUsd } from '@/lib/format'
import { placeFields, placeOf, type Places } from '@/lib/places'
import { CachePanel, DatabasePanel, ServerDatabasePanel } from './data-panels'
import { NetworkPanel } from './network-panel'
import { ServersPanel } from './servers-panel'
import { ServicesPanel } from './services-panel'
import { useEstimate } from './use-estimate'

/** Lines of the price that are not a service of the project. */
const PART: Record<string, string> = {
  network: 'Public addresses',
  balancer: 'Load balancer',
  cdn: 'CloudFront (free tier)',
  alarms: 'Alarms',
  site: 'Files of the site',
  logs: 'Logs',
  registry: 'Images',
  database: 'Database',
  cache: 'Cache',
  secrets: 'Secrets'
}

function AwsPrice({ estimate, children }: { estimate: Estimate | null; children: React.ReactNode }) {
  return (
    <>
      <p aria-live="polite" className="text-2xl font-semibold tabular-nums">
        {estimate ? <Rolling value={estimate.monthly_usd} format={{ style: 'currency', currency: 'USD' }} /> : '—'}
        <span className="text-sm font-normal text-muted-foreground"> a month to AWS</span>
      </p>
      {estimate ? (
        <ul className="space-y-1 text-sm">
          {estimate.lines.map((line) => (
            <li key={line.part} className="flex justify-between gap-3" title={line.basis}>
              <span className="text-muted-foreground">{PART[line.part] ?? line.part}</span>
              <span className="tabular-nums">{formatUsd(line.monthly_usd)}</span>
            </li>
          ))}
        </ul>
      ) : null}
      {children}
    </>
  )
}

/** The settings, and what is typed as a list. Numbers have their limits from the browser. */
const Rules = z.object({ s: z.custom<EnvironmentSettings>(), cidrs: addressList, ports: portList })
type Values = z.infer<typeof Rules>
const valuesOf = (s: EnvironmentSettings): Values => ({
  s,
  cidrs: s.allowed_cidrs.join(', '),
  ports: s.egress_ports.join(', ')
})

export function SettingsForm({
  environment: e,
  estimate: saved,
  places,
  canAdmin,
  isOwner
}: {
  environment: Environment
  /** what the project's code needs here; null when the API did not answer */
  estimate: Estimate | null
  places: Places
  canAdmin: boolean
  isOwner: boolean
}) {
  const router = useRouter()
  // what is saved, as far as this page knows; a form that began anew would lose what somebody typed
  const [base, setBase] = useState<EnvironmentSettings>(e.settings)
  const form = useForm<Values>({ resolver: zodResolver(Rules), defaultValues: valuesOf(e.settings), mode: 'onTouched' })
  const [s, cidrs, ports] = useWatch({ control: form.control, name: ['s', 'cidrs', 'ports'] })
  const [busy, setBusy] = useState(false)
  const [state, setState] = useState<'editing' | 'saving' | 'saved' | 'failed'>('editing')
  const [failure, setFailure] = useState<ApiFailure | null>(null)
  const settings = {
    ...s,
    services: serviceChanges(base.services, s.services),
    allowed_cidrs: parseCidrs(cidrs),
    egress_ports: portsOf(ports)
  }
  const onServer = e.server_id !== null
  const estimate = useEstimate(e.id, saved, settings)
  const disabled = !canAdmin || busy
  const runsCode = !estimate?.site || estimate.services.length > 0
  const now = () => form.getValues('s')
  const set = (change: Partial<EnvironmentSettings>) => form.setValue('s', { ...now(), ...change })
  const setDatabase = (change: Partial<EnvironmentSettings['database']>) => set({ database: { ...now().database, ...change } })
  const setCache = (change: Partial<EnvironmentSettings['cache']>) => set({ cache: { ...now().cache, ...change } })

  const changed = changedNames(base, { ...settings, services: s.services })

  function discard() {
    form.reset(valuesOf(base))
    setFailure(null)
  }

  const save = form.handleSubmit(async () => {
    setState('saving')
    const saved = await patch({ settings })
    if (saved) form.reset(valuesOf(saved))
    setState(saved ? 'saved' : 'failed')
  })

  /** The settings as they are afterwards; null when it did not work. */
  async function patch(body: unknown): Promise<EnvironmentSettings | null> {
    setBusy(true)
    setFailure(null)
    const result = await apiFetch(`/environments/${e.id}`, EnvironmentSchema, { method: 'PATCH', body })
    setBusy(false)
    if (!result.ok) {
      setFailure(result)
      return null
    }
    // another place can change a setting with it; what somebody changed here and did not save stays
    const latest = result.data.settings
    const moved = Object.entries(latest).filter(
      ([name, value]) => JSON.stringify(value) !== JSON.stringify(base[name as keyof EnvironmentSettings])
    )
    setBase(latest)
    set(Object.fromEntries(moved))
    router.refresh()
    return latest
  }

  return (
    <form className="grid gap-x-10 gap-y-6 wide:grid-cols-[minmax(0,1fr)_22rem]" onSubmit={(event) => void save(event)}>
      <div className="space-y-6">
        {e.has_infrastructure ? null : (
          <Panel title="Where it runs">
            <Field label="Place">
              {(control) => (
                <PlaceSelect
                  {...control}
                  value={placeOf(e)}
                  places={places}
                  empty={placeOf(e) ? undefined : 'Not chosen yet'}
                  disabled={disabled}
                  onChange={(value) => void patch(placeFields(value))}
                />
              )}
            </Field>
            {places.accounts.length || places.servers.length ? null : (
              <p className="text-sm text-muted-foreground">
                Nothing to choose from yet. <ConnectLinks />.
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
              <label key={value} className="flex min-h-6 items-start gap-2.5">
                <input
                  type="radio"
                  name="access"
                  className="mt-0.5 size-4 shrink-0 accent-info"
                  checked={s.access === value}
                  disabled={disabled}
                  onChange={() => set({ access: value })}
                />
                {text}
              </label>
            ))}
          </div>
          {s.access === 'private' ? (
            <Field
              label="Addresses"
              error={form.formState.errors.cidrs?.message}
              hint="IPv4 addresses or ranges, separated by commas. Search the web for “my IP” to find yours."
            >
              {(control) => (
                <Input
                  {...control}
                  className="font-mono"
                  placeholder="203.0.113.7, 198.51.100.0/24"
                  {...form.register('cidrs')}
                  disabled={!canAdmin}
                  readOnly={busy}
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
            fixed={onServer && !s.grows}
            onServer={onServer}
            grows={s.grows}
            onGrows={(grows) => set({ grows })}
            disabled={disabled}
            onSize={set}
            onOwn={(services) => set({ services })}
          />
        ) : null}

        {runsCode && onServer && !e.preview ? (
          <ServersPanel
            environment={e}
            servers={places.servers}
            disabled={disabled}
            onChange={(other_server_ids) => void patch({ other_server_ids })}
          />
        ) : null}

        {runsCode && !onServer ? (
          <NetworkPanel
            environment={e}
            value={s.network}
            sharesWith={estimate?.shares_with ?? null}
            disabled={disabled}
            onChange={(network) => set({ network })}
          />
        ) : null}

        {runsCode && !onServer ? (
          <Panel title="Logs and outgoing connections">
            <div className="grid gap-4 sm:grid-cols-2">
              <Field label="Keep logs for">
                {(control) => (
                  <Select
                    {...control}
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
              <Field
                label="Extra outgoing ports"
                error={form.formState.errors.ports?.message}
                hint="HTTPS (443) is always open. For example 587 for mail."
              >
                {(control) => (
                  <Input {...control} className="font-mono" inputMode="numeric" {...form.register('ports')} readOnly={disabled} />
                )}
              </Field>
            </div>
          </Panel>
        ) : null}

        {estimate?.database === null ? null : onServer ? (
          <ServerDatabasePanel value={s.database} disabled={disabled} onChange={setDatabase} />
        ) : (
          <DatabasePanel value={s.database} disabled={disabled} onChange={setDatabase} />
        )}
        {estimate?.cache && !onServer ? <CachePanel value={s.cache} disabled={disabled} onChange={setCache} /> : null}
        {canAdmin ? <SaveBar changed={changed} state={state} onDiscard={discard} /> : null}
      </div>

      <div className="space-y-6 wide:sticky wide:top-20 wide:self-start">
        <Panel title={onServer ? 'Room these settings take' : 'Price of these settings'}>
          {onServer ? (
            <>
              <p aria-live="polite" className="text-2xl font-semibold tabular-nums">
                {estimate?.memory_mb ? formatMemory(estimate.memory_mb) : '—'}
                <span className="text-sm font-normal text-muted-foreground">
                  {e.other_servers.length ? ` of memory on ${e.other_servers.length + 1} servers` : ' of memory'}
                </span>
              </p>
              <p className="text-sm text-muted-foreground">
                You pay nothing to AWS for it. {s.grows ? 'More copies start only while the server has room for them. ' : ''}A
                plan that needs more than the server has is blocked before anybody can approve it.
              </p>
            </>
          ) : (
            <AwsPrice estimate={estimate}>
              <NumberField
                label="Budget (USD a month)"
                hint="A plan that costs more is blocked before anybody can approve it."
                value={s.monthly_budget_usd}
                min={1}
                max={10000}
                disabled={disabled}
                onChange={(monthly_budget_usd) => set({ monthly_budget_usd })}
              />
            </AwsPrice>
          )}
          {failure ? <ErrorState failure={failure} /> : null}
          {failure?.details ? (
            <ul className="list-disc space-y-1 ps-5 text-sm text-destructive">
              {failure.details.map((d) => (
                <li key={`${d.setting}-${d.message}`}>{d.message}</li>
              ))}
            </ul>
          ) : null}
          <p className="text-xs text-muted-foreground">
            Saving changes nothing that runs. The next release shows the exact plan for approval.
          </p>
        </Panel>
        {canAdmin ? (
          <Panel title="Who sees and decides" description="These count at once, without a deployment.">
            <Option
              title="Two people for every deployment"
              text="Whoever asks for a deployment cannot approve it. Only an owner can switch this off."
              checked={e.four_eyes}
              disabled={busy || (e.four_eyes && !isOwner)}
              onChange={(four_eyes) => void patch({ four_eyes })}
            />
            <Option
              title="A second factor for every approval"
              text="Approving and destroying take a person who signed in through GitHub or GitLab with two-factor authentication. Tokens cannot approve then. Only an owner can switch this off."
              checked={e.second_factor}
              disabled={busy || (e.second_factor && !isOwner)}
              onChange={(second_factor) => void patch({ second_factor })}
            />
            <Option
              title="Restrict this environment"
              text="Variables and logs only for admins, and for people with a role in this environment."
              checked={e.restricted}
              disabled={busy}
              onChange={(restricted) => void patch({ restricted })}
            />
            <Option
              title="The assistant may read log lines"
              text="When somebody who can see the logs asks it something. Log lines can hold data of your visitors, and they go to a language model."
              checked={e.assistant_logs}
              disabled={busy}
              onChange={(assistant_logs) => void patch({ assistant_logs })}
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
            {e.protected ? (
              <ConfirmAction
                strength="ask"
                title="Lift the protection?"
                consequences={
                  <p>Admins can destroy {e.name} and everything in it after that. Protect it again when you are done.</p>
                }
                cancel="Keep it protected"
                confirm="Lift the protection"
                working="Lifting…"
                onConfirm={async () => ((await patch({ protected: false })) ? undefined : 'It did not work. The page says why.')}
              >
                <Button variant="outline" disabled={busy || !isOwner}>
                  Lift the protection…
                </Button>
              </ConfirmAction>
            ) : (
              <Button type="button" variant="outline" disabled={busy} onClick={() => void patch({ protected: true })}>
                Protect this environment
              </Button>
            )}
          </Panel>
        ) : null}
      </div>
    </form>
  )
}

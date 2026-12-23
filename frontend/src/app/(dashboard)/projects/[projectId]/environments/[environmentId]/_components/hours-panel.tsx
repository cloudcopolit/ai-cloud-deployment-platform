import { useEffect, useState } from 'react'

import { CheckboxField, Field, Option } from '@/components/app/field'
import { Money } from '@/components/app/money'
import { SaveBar } from '@/components/app/save-bar'
import { ErrorState, Notice } from '@/components/app/states'
import { Time } from '@/components/app/time'
import { Panel } from '@/components/deployments/panel'
import { Input } from '@/components/ui/input'
import { Select } from '@/components/ui/select'
import { Skeleton } from '@/components/ui/skeleton'
import { apiFetch } from '@/lib/api/client'
import type { ApiFailure } from '@/lib/api/result'
import { HoursSchema, type Environment, type Hours, type WorkingHours } from '@/lib/api/schemas'
import { changedParts, HOURS_NAMES, usualDays, WEEK } from '@/lib/deployments/previews'
import { may } from '@/lib/permissions'
import { useLoaded } from '@/lib/use-loaded'

/** Somebody who turns it on for the first time starts from their own week. */
function begin(rule: WorkingHours): WorkingHours {
  if (rule.on) return rule
  const timezone = Intl.DateTimeFormat().resolvedOptions().timeZone || rule.timezone
  return { ...rule, on: true, timezone, days: usualDays(timezone) }
}

function zones(current: string): string[] {
  const all = Intl.supportedValuesOf('timeZone')
  return all.includes(current) ? all : [current, ...all]
}

function HoursForm({ environment, data, onSaved }: { environment: Environment; data: Hours; onSaved: (data: Hours) => void }) {
  const [rule, setRule] = useState(data.rule)
  const [saves, setSaves] = useState(data.saves_usd ?? null)
  const [state, setState] = useState<'editing' | 'saving' | 'saved' | 'failed'>('editing')
  const [failure, setFailure] = useState<ApiFailure | null>(null)
  const path = `/environments/${environment.id}/hours`
  const disabled = !may(environment, 'environments') || state === 'saving'
  const set = (change: Partial<WorkingHours>) => setRule((old) => ({ ...old, ...change }))
  const wanted = JSON.stringify(rule)

  useEffect(() => {
    const stop = new AbortController()
    const timer = setTimeout(() => {
      void apiFetch(`${path}/estimate`, HoursSchema, { method: 'POST', body: JSON.parse(wanted), signal: stop.signal })
        .then((answer) => answer.ok && setSaves(answer.data.saves_usd ?? null))
        .catch(() => undefined)
    }, 400)
    return () => {
      clearTimeout(timer)
      stop.abort()
    }
  }, [path, wanted])

  async function save() {
    setState('saving')
    const answer = await apiFetch(path, HoursSchema, { method: 'PUT', body: rule })
    setState(answer.ok ? 'saved' : 'failed')
    setFailure(answer.ok ? null : answer)
    if (answer.ok) onSaved(answer.data)
  }

  return (
    <form
      className="space-y-4"
      onSubmit={(event) => {
        event.preventDefault()
        void save()
      }}
    >
      <Option
        title={`Run ${environment.name} only at these times`}
        text="Outside of them its copies and its database are stopped, and nobody can open it. The data stays."
        checked={rule.on}
        disabled={disabled}
        onChange={(on) => (on ? setRule(data.rule.on ? data.rule : begin(rule)) : set({ on }))}
      />
      {rule.on ? (
        <>
          {environment.size === 'production' ? (
            <Notice tone="warning" title="This is production">
              Your customers cannot open it outside of these hours.
            </Notice>
          ) : null}
          <fieldset disabled={disabled}>
            <legend className="mb-1.5 text-sm font-medium">Days</legend>
            <div className="flex flex-wrap gap-x-5 gap-y-2">
              {WEEK.map(({ day, name }) => (
                <CheckboxField
                  key={day}
                  checked={rule.days.includes(day)}
                  onChange={(event) =>
                    set({
                      days: WEEK.map((one) => one.day).filter((one) =>
                        one === day ? event.target.checked : rule.days.includes(one)
                      )
                    })
                  }
                >
                  {name}
                </CheckboxField>
              ))}
            </div>
          </fieldset>
          <div className="grid gap-4 sm:grid-cols-[8rem_8rem_minmax(0,1fr)]">
            <Field label="From">
              {(control) => (
                <Input
                  {...control}
                  type="time"
                  required
                  value={rule.start}
                  disabled={disabled}
                  onChange={(event) => set({ start: event.target.value })}
                />
              )}
            </Field>
            <Field label="Until">
              {(control) => (
                <Input
                  {...control}
                  type="time"
                  required
                  value={rule.end}
                  disabled={disabled}
                  onChange={(event) => set({ end: event.target.value })}
                />
              )}
            </Field>
            <Field label="Time zone">
              {(control) => (
                <Select
                  {...control}
                  value={rule.timezone}
                  disabled={disabled}
                  onChange={(event) => set({ timezone: event.target.value })}
                >
                  {zones(rule.timezone).map((zone) => (
                    <option key={zone}>{zone}</option>
                  ))}
                </Select>
              )}
            </Field>
          </div>
          <Option
            title="Stop the database as well"
            text="It costs most of the money, and needs several minutes to start again in the morning."
            checked={rule.database}
            disabled={disabled}
            onChange={(database) => set({ database })}
          />
          <p aria-live="polite" className="text-sm">
            {saves === null ? null : (
              <>
                You pay about <Money usd={saves} className="font-medium" /> less a month to AWS. The load balancer, storage and a
                cache cost the same all the time.
              </>
            )}
          </p>
        </>
      ) : null}
      {failure ? <ErrorState failure={failure} /> : null}
      <SaveBar
        changed={changedParts(HOURS_NAMES, data.rule, rule)}
        state={state}
        said="Saved. It counts from now on, without a deployment."
        onDiscard={() => setRule(data.rule)}
      />
    </form>
  )
}

/** When an environment on AWS runs. */
export function HoursPanel({ environment }: { environment: Environment }) {
  const path = `/environments/${environment.id}`
  const { answer, set } = useLoaded(`${path}/hours`, HoursSchema)
  const [busy, setBusy] = useState(false)
  if (environment.server_id) return null

  async function back() {
    setBusy(true)
    const now = await apiFetch(`${path}/awake`, HoursSchema, { method: 'DELETE' })
    setBusy(false)
    if (now.ok) set(now.data)
  }

  return (
    <Panel title="Working hours" description="For a copy that nobody needs at night or on free days.">
      {!answer ? <Skeleton className="h-16" /> : null}
      {answer && !answer.ok ? <ErrorState failure={answer} /> : null}
      {answer?.ok ? (
        <>
          {answer.data.awake_until ? (
            <Notice title="It stays on for now">
              Until <Time at={answer.data.awake_until} show="exact" />.{' '}
              {may(environment, 'deploy') ? (
                <button type="button" className="underline underline-offset-4" disabled={busy} onClick={() => void back()}>
                  Follow the hours again
                </button>
              ) : null}
            </Notice>
          ) : null}
          {answer.data.error ? <Notice tone="warning" title={answer.data.error} /> : null}
          <HoursForm key={JSON.stringify(answer.data.rule)} environment={environment} data={answer.data} onSaved={set} />
        </>
      ) : null}
    </Panel>
  )
}

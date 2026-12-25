'use client'

import Link from '@/components/app/link'
import { useRouter } from 'next/navigation'
import { useState } from 'react'
import { CheckCircle2, OctagonX } from 'lucide-react'

import { AskAbout } from '@/components/app/ask-about'
import { DataTable } from '@/components/app/data-table'
import { NumberField, Option } from '@/components/app/field'
import { SaveBar } from '@/components/app/save-bar'
import { Section } from '@/components/app/section'
import { ErrorState, Notice } from '@/components/app/states'
import { Time } from '@/components/app/time'
import { Panel } from '@/components/deployments/panel'
import { apiFetch } from '@/lib/api/client'
import type { ApiFailure } from '@/lib/api/result'
import { EnvironmentSchema, type Alert, type Alerts, type Environment, type EnvironmentSettings } from '@/lib/api/schemas'
import { formatDuration } from '@/lib/format'

type Wanted = EnvironmentSettings['alerts']
const NAMES: Record<keyof Wanted, string> = {
  site: 'the check from outside',
  resources: 'processor, memory, storage and errors',
  cpu_percent: 'limit of the processor',
  memory_percent: 'limit of the memory',
  errors_percent: 'limit of errors'
}

const lasted = (alert: Alert) =>
  alert.closed_at ? formatDuration(Date.parse(alert.closed_at) - Date.parse(alert.opened_at)) : 'goes on'

function Now({ alerts, wanted }: { alerts: Alerts; wanted: Wanted }) {
  if (alerts.open.length)
    return (
      <ul className="divide-y rounded-xl border border-destructive/60">
        {alerts.open.map((alert) => (
          <li key={alert.id} className="flex gap-3 p-4">
            <OctagonX className="mt-0.5 size-5 shrink-0 text-destructive" aria-hidden />
            <div>
              <p className="max-w-prose font-medium">{alert.message}</p>
              <p className="text-sm text-muted-foreground">
                Since <Time at={alert.opened_at} show="both" />
              </p>
              <AskAbout question={`Why this: “${alert.message}” What can I do?`}>Ask the assistant</AskAbout>
            </div>
          </li>
        ))}
      </ul>
    )
  if (!wanted.site && !wanted.resources)
    return <Notice title="Nobody looks at this environment">Turn on what you want to be told about.</Notice>
  return (
    <p className="flex items-center gap-2">
      <CheckCircle2 className="size-5 text-success" aria-hidden /> Nothing is wrong
      {alerts.site?.checked_at ? (
        <span className="text-sm text-muted-foreground">
          {alerts.site.result}, <Time at={alerts.site.checked_at} />
        </span>
      ) : null}
    </p>
  )
}

export function AlertsPanel({
  environment: e,
  teamId,
  alerts,
  canAdmin
}: {
  environment: Environment
  teamId: string
  alerts: Alerts
  canAdmin: boolean
}) {
  const router = useRouter()
  const [saved, setSaved] = useState(e.settings.alerts)
  const [wanted, setWanted] = useState(saved)
  const [state, setState] = useState<'editing' | 'saving' | 'saved' | 'failed'>('editing')
  const [failure, setFailure] = useState<ApiFailure | null>(null)
  const set = (change: Partial<Wanted>) => {
    setState('editing')
    setWanted((before) => ({ ...before, ...change }))
  }
  const changed = (Object.keys(NAMES) as (keyof Wanted)[])
    .filter((name) => wanted[name] !== saved[name])
    .map((name) => NAMES[name])
  const disabled = !canAdmin || state === 'saving'
  const onServer = e.server_id !== null

  async function save(event: React.FormEvent) {
    event.preventDefault()
    setState('saving')
    setFailure(null)
    const result = await apiFetch(`/environments/${e.id}`, EnvironmentSchema, {
      method: 'PATCH',
      body: { settings: { alerts: wanted } }
    })
    setState(result.ok ? 'saved' : 'failed')
    if (!result.ok) return setFailure(result)
    setSaved(result.data.settings.alerts)
    setWanted(result.data.settings.alerts)
    router.refresh()
  }

  return (
    <div className="grid gap-x-10 gap-y-8 wide:grid-cols-[minmax(0,1fr)_26rem]">
      <div className="min-w-0 space-y-8">
        <Section id="now" title="Now">
          <Now alerts={alerts} wanted={saved} />
          {alerts.waits_for_deployment ? (
            <Notice tone="warning" title="The alarms come with the next release">
              They are made in your AWS account, so you see and approve them in the plan like everything else.
            </Notice>
          ) : null}
        </Section>
        <Section id="past" title="Over">
          <DataTable
            caption="Alerts that are over"
            rows={alerts.past}
            rowKey={(alert) => alert.id}
            empty={<p className="text-sm text-muted-foreground">There was none in the last 180 days.</p>}
            columns={[
              { id: 'what', header: 'What', lead: true, cell: (alert) => <span className="font-medium">{alert.message}</span> },
              {
                id: 'when',
                header: 'Began',
                by: (alert) => alert.opened_at,
                cell: (alert) => <Time at={alert.opened_at} show="both" />
              },
              { id: 'long', header: 'Lasted', cell: (alert) => <span className="whitespace-nowrap">{lasted(alert)}</span> }
            ]}
            sort={{ id: 'when', down: true }}
          />
        </Section>
      </div>
      <form onSubmit={(event) => void save(event)} className="space-y-6">
        <Panel title="What we look at" description={canAdmin ? undefined : 'Only admins and owners of the team can change this.'}>
          <div className="space-y-4">
            <Option
              title="Open the application from outside once a minute"
              text="Three bad answers in a row are an alert, two good ones end it. This counts as soon as you save it and costs nothing."
              checked={wanted.site}
              disabled={disabled}
              onChange={(site) => set({ site })}
            />
            <Option
              title="Processor, memory, storage and errors"
              text={
                onServer
                  ? 'Your server compares them once a minute with the limits below and tells us when something is over them.'
                  : 'As alarms in your AWS account. AWS takes $0.10 a month for each number watched; the plan of the next release shows the sum.'
              }
              checked={wanted.resources}
              disabled={disabled}
              onChange={(resources) => set({ resources })}
            />
            {wanted.resources ? (
              <div className="grid gap-4 sm:grid-cols-3">
                <NumberField
                  label="Processor (%)"
                  value={wanted.cpu_percent}
                  min={50}
                  max={99}
                  disabled={disabled}
                  onChange={(cpu_percent) => set({ cpu_percent })}
                />
                <NumberField
                  label="Memory (%)"
                  value={wanted.memory_percent}
                  min={50}
                  max={99}
                  disabled={disabled}
                  onChange={(memory_percent) => set({ memory_percent })}
                />
                <NumberField
                  label="Errors (%)"
                  value={wanted.errors_percent}
                  min={1}
                  max={100}
                  disabled={disabled}
                  onChange={(errors_percent) => set({ errors_percent })}
                />
              </div>
            ) : null}
          </div>
          {failure ? <ErrorState failure={failure} /> : null}
        </Panel>
        <SaveBar
          changed={changed}
          state={state}
          said={
            saved.resources && !onServer ? 'Saved. Alarms in AWS come with the next release.' : 'Saved. It counts from now on.'
          }
          onDiscard={() => setWanted(saved)}
        />
        <p className="text-sm text-muted-foreground">
          Who is told, and where, is set for the whole team:{' '}
          <Link href={`/team/${teamId}?tab=notifications`} className="underline underline-offset-4">
            Notifications
          </Link>
          .
        </p>
      </form>
    </div>
  )
}

import { Field } from '@/components/app/field'
import { PageHeader } from '@/components/app/page-header'
import { ErrorState } from '@/components/app/states'
import { StatusBadge } from '@/components/app/status-badge'
import { Input } from '@/components/ui/input'
import { Action } from '~/components/action'
import { Time } from '~/components/time'
import { get, getMe, type Schemas } from '~/lib/api'

export const metadata = { title: 'Switches' }

export default async function SwitchesPage() {
  const [found, me] = await Promise.all([get<Schemas['SwitchRead'][]>('/switches'), getMe()])
  if (!found.ok) return <ErrorState failure={found} />
  const may = me.ok && me.data.permissions.includes('switches')
  return (
    <>
      <PageHeader
        title="Switches"
        description="Stop a part of CloudPilot during an incident. Only new work stops; what runs at customers goes on."
      />
      <ul className="space-y-3">
        {found.data.map((part) => (
          <li key={part.key} className="flex flex-wrap items-start justify-between gap-4 rounded-xl border bg-card p-4">
            <div className="max-w-2xl min-w-0 space-y-1 text-sm">
              <h2 className="flex items-center gap-2 text-lg font-semibold">
                {part.name} <StatusBadge tone={part.on ? 'ok' : 'bad'} label={part.on ? 'On' : 'Off'} />
              </h2>
              <p className="text-muted-foreground">When off: {part.when_off}</p>
              {part.except_teams.length ? (
                <p>
                  {part.on ? 'Off' : 'On'} for {part.except_teams.map((team) => team.name).join(', ')}
                </p>
              ) : null}
              {part.note && !part.on ? <p>Customers read: “{part.note}”</p> : null}
              {part.changed_by ? (
                <p className="text-xs text-muted-foreground">
                  {part.changed_by}, <Time at={part.changed_at} />
                </p>
              ) : null}
            </div>
            {may ? <Turn part={part} /> : null}
          </li>
        ))}
      </ul>
    </>
  )
}

function Turn({ part }: { part: Schemas['SwitchRead'] }) {
  return (
    <Action
      label={part.on ? 'Turn off' : 'Turn on'}
      title={`${part.on ? 'Turn off' : 'Turn on'}: ${part.name}`}
      explain={part.on ? part.when_off : 'New work starts again at once.'}
      path={`/switches/${part.key}`}
      method="PUT"
      body={{ on: !part.on }}
      lists={['except_teams']}
      tone={part.on ? 'destructive' : 'outline'}
      fields={
        <>
          {part.on ? (
            <Field label="What customers read" optional>
              {(control) => <Input {...control} name="note" maxLength={300} placeholder="We look into a problem with AWS." />}
            </Field>
          ) : null}
          <Field label="The other way round for these teams" optional>
            {(control) => (
              <Input {...control} name="except_teams" placeholder="Ids of teams, separated by spaces" className="font-mono" />
            )}
          </Field>
        </>
      }
    />
  )
}

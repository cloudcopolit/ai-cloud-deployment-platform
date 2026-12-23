import { PageHeader } from '@/components/app/page-header'
import { ErrorState } from '@/components/app/states'
import { Badge } from '@/components/ui/badge'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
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
              <h2 className="flex items-center gap-2 font-display text-lg font-semibold">
                {part.name} <Badge variant={part.on ? 'success' : 'destructive'}>{part.on ? 'On' : 'Off'}</Badge>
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
            <div className="grid gap-1.5">
              <Label htmlFor="note">What customers read (optional)</Label>
              <Input id="note" name="note" maxLength={300} placeholder="We look into a problem with AWS." />
            </div>
          ) : null}
          <div className="grid gap-1.5">
            <Label htmlFor="except_teams">The other way round for these teams (optional)</Label>
            <Input id="except_teams" name="except_teams" placeholder="Ids of teams, separated by spaces" className="font-mono" />
          </div>
        </>
      }
    />
  )
}

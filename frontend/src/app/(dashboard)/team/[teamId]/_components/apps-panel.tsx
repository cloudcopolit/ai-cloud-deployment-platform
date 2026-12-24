import Link from '@/components/app/link'
import { z } from 'zod'

import { ConfirmAction } from '@/components/app/confirm-action'
import { CopyButton } from '@/components/app/copy-button'
import { DataTable } from '@/components/app/data-table'
import { Option } from '@/components/app/field'
import { ErrorState } from '@/components/app/states'
import { Time } from '@/components/app/time'
import { Panel } from '@/components/deployments/panel'
import { Button } from '@/components/ui/button'
import { TeamSchema, type ConnectedApps, type Team } from '@/lib/api/schemas'
import { may } from '@/lib/permissions'
import { useChange } from './use-change'

function ToCopy({ name, text }: { name: string; text: string }) {
  return (
    <div>
      <dt className="text-xs text-muted-foreground">{name}</dt>
      <dd className="mt-1 flex items-center gap-2">
        <code className="min-w-0 flex-1 rounded-md border bg-muted px-3 py-2 font-mono text-xs break-all">{text}</code>
        <CopyButton text={text} what={name} />
      </dd>
    </div>
  )
}

/** Claude, Cursor or another assistant that speaks the Model Context Protocol (ADR-078). */
export function AppsPanel({ team, connected }: { team: Team; connected: ConnectedApps }) {
  const { busy, failure, change } = useChange()
  const manages = may(team, 'members')
  const usable = team.apps || manages

  return (
    <Panel
      title="Assistants you already use"
      description="Claude, Cursor and others that speak MCP can look at your environments and suggest changes, from where you work."
    >
      <p className="max-w-prose text-sm text-muted-foreground">
        They see what the person who connected them sees, never values of variables, and lines of logs only where you allow it for
        our own assistant. A suggestion becomes a plan, and a person approves it here. What they read goes to the company behind
        them.{' '}
        <Link href="/guide/apps" className="text-foreground underline underline-offset-4">
          How to connect one
        </Link>
      </p>
      <Option
        title={`Members of ${team.name} may connect assistants`}
        text={manages ? 'Off stops every one that a member connected, at once.' : 'An admin or owner decides this.'}
        checked={team.apps}
        disabled={!manages || busy}
        onChange={(on) => void change('PATCH', `/teams/${team.id}`, TeamSchema, { apps: on })}
      />
      {usable ? (
        <dl className="space-y-3 text-sm">
          <ToCopy name="Address to give an assistant" text={connected.address} />
          <ToCopy name="Claude Code, in a terminal" text={`claude mcp add --transport http cloudpilot ${connected.address}`} />
        </dl>
      ) : null}
      {failure ? <ErrorState failure={failure} /> : null}
      {connected.apps.length ? (
        <DataTable
          caption="Connected assistants"
          rows={connected.apps}
          rowKey={(app) => app.id}
          wide
          empty={null}
          columns={[
            {
              id: 'name',
              header: 'Name',
              lead: true,
              cell: (app) => (
                <>
                  <span className="font-medium">{app.name}</span>
                  <span className="block text-xs text-muted-foreground">
                    {app.goes_to === 'this computer' ? 'On a computer' : app.goes_to}
                  </span>
                </>
              )
            },
            { id: 'who', header: 'For', cell: (app) => app.user_name ?? 'Somebody' },
            { id: 'may', header: 'May', cell: (app) => (app.scopes.includes('propose') ? 'Look and suggest' : 'Look') },
            { id: 'since', header: 'Since', cell: (app) => <Time at={app.created_at} /> },
            {
              id: 'end',
              header: 'Connection',
              align: 'end',
              cell: (app) => (
                <ConfirmAction
                  strength="ask"
                  title={`Disconnect ${app.name}?`}
                  consequences={<p>It is out at once. Whoever connected it can let it in again.</p>}
                  confirm="Disconnect"
                  working="Disconnecting…"
                  onConfirm={async () => {
                    const gone = await change('DELETE', `/teams/${team.id}/apps/${app.id}`, z.unknown())
                    if (gone === null) return 'It did not work. The page says why.'
                  }}
                >
                  <Button variant="outline" size="sm" disabled={busy}>
                    Disconnect…<span className="sr-only"> {app.name}</span>
                  </Button>
                </ConfirmAction>
              )
            }
          ]}
        />
      ) : null}
    </Panel>
  )
}

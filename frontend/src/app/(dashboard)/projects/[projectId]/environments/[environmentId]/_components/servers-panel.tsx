import Link from '@/components/app/link'

import { CheckboxField } from '@/components/app/field'
import { Panel } from '@/components/deployments/panel'
import type { Environment, Server } from '@/lib/api/schemas'

const MOST = 4

/** Other servers that run copies of an environment as well (ADR-084). They count from the next deployment on. */
export function ServersPanel({
  environment: e,
  servers,
  disabled,
  onChange
}: {
  environment: Environment
  servers: Server[]
  disabled: boolean
  onChange: (other_server_ids: string[]) => void
}) {
  const main = servers.find((server) => server.id === e.server_id)
  const others = servers.filter((server) => server.id !== e.server_id)
  const chosen = e.other_servers.map((server) => server.id)
  if (!main) return null
  const address = main.inner_address ?? main.address

  return (
    <Panel
      title="More servers"
      description={`They run copies of what answers visitors. The address, the database, the cache and workers stay on ${main.name}: when that one is off, the application is off.`}
    >
      {others.length ? (
        <fieldset className="space-y-2" disabled={disabled}>
          <legend className="sr-only">Servers that run copies as well</legend>
          {others.map((server) => {
            const on = chosen.includes(server.id)
            return (
              <CheckboxField
                key={server.id}
                checked={on}
                disabled={disabled || (!on && chosen.length >= MOST)}
                onChange={() => onChange(on ? chosen.filter((id) => id !== server.id) : [...chosen, server.id])}
              >
                {server.name}
                <span className="block text-xs text-muted-foreground">
                  {server.facts
                    ? `${server.facts.cpus} CPU${server.facts.cpus === 1 ? '' : 's'}, ${(server.facts.memory_mb / 1024).toFixed(1)} GB memory`
                    : 'Not connected yet'}
                  {server.online ? '' : ', not heard of lately'}
                </span>
              </CheckboxField>
            )
          })}
        </fieldset>
      ) : (
        <p className="text-sm text-muted-foreground">
          Your team has no other server.{' '}
          <Link href="/servers" className="text-foreground underline underline-offset-4">
            Connect one
          </Link>
          .
        </p>
      )}
      {chosen.length ? (
        <p className="text-sm">
          They call {main.name} at <span className="font-mono">{address ?? 'an address nobody knows yet'}</span>, port{' '}
          <span className="font-mono">{e.bridge_port}</span>, encrypted. Open this port for them in the firewall in front of it;
          the other servers need no open port. A private address can be entered on the page{' '}
          <Link href="/servers" className="underline underline-offset-4">
            Servers
          </Link>
          .
        </p>
      ) : null}
    </Panel>
  )
}

'use client'

import Link from 'next/link'

import { ErrorState } from '@/components/app/states'
import { StatusBadge } from '@/components/app/status-badge'
import type { Schemas } from '~/lib/api'
import { useNow } from '~/lib/live'
import { Cell, Table } from './table'
import { Time } from './time'

export function ServersNow({ initial }: { initial: Schemas['ServerRow'][] }) {
  const { now, failure } = useNow('/servers', initial)
  return (
    <>
      {failure ? <ErrorState failure={failure} /> : null}
      <Table
        label="Servers"
        head={['Server', 'Customer', 'State', 'Last heard of', 'Agent', 'System']}
        empty="No customer connected a server yet."
      >
        {now.map((server) => (
          <tr key={server.id}>
            <Cell className="font-medium">{server.name}</Cell>
            <Cell>
              <Link href={`/customers/${server.team_id}`} prefetch={false} className="hover:underline">
                {server.team}
              </Link>
            </Cell>
            <Cell>
              {server.status === 'PENDING' ? (
                <StatusBadge tone="muted" label="Not installed yet" />
              ) : server.online ? (
                <StatusBadge tone="ok" label="Answers" />
              ) : (
                <StatusBadge tone="warn" label="Silent" />
              )}
            </Cell>
            <Cell>
              <Time at={server.seen_at} />
            </Cell>
            <Cell>
              <span className="font-mono text-xs">{server.agent_version ?? '—'}</span>
              {server.old_key ? <StatusBadge tone="warn" label="Obeys the old key" /> : null}
            </Cell>
            <Cell>{server.system ?? '—'}</Cell>
          </tr>
        ))}
      </Table>
    </>
  )
}

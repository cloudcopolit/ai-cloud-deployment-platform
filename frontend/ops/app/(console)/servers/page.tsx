import Link from 'next/link'

import { PageHeader } from '@/components/app/page-header'
import { ErrorState } from '@/components/app/states'
import { StatusBadge } from '@/components/app/status-badge'
import { Cell, Table } from '~/components/table'
import { Time } from '~/components/time'
import { get, type Schemas } from '~/lib/api'

export const metadata = { title: 'Servers' }

export default async function ServersPage() {
  const found = await get<Schemas['ServerRow'][]>('/servers')
  return (
    <>
      <PageHeader title="Servers" description="Customers’ own servers and the agent on them." />
      {found.ok ? (
        <Table
          label="Servers"
          head={['Server', 'Customer', 'State', 'Last heard of', 'Agent', 'System']}
          empty="No customer connected a server yet."
        >
          {found.data.map((server) => (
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
      ) : (
        <ErrorState failure={found} />
      )}
    </>
  )
}

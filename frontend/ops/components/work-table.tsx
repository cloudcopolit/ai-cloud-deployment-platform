import Link from 'next/link'

import type { Schemas } from '~/lib/api'
import { words } from '~/lib/text'
import { Cell, Table } from './table'
import { Time } from './time'
import { WorkStatus } from './work-status'

export function WorkTable({
  rows,
  label,
  empty,
  team = true
}: {
  rows: Schemas['WorkRow'][]
  label: string
  empty: string
  team?: boolean
}) {
  const head = ['Work', ...(team ? ['Customer'] : []), 'Project', 'Status', 'What happened', 'Asked for']
  return (
    <Table label={label} head={head} empty={empty}>
      {rows.map((row) => (
        <tr key={row.id}>
          <Cell>
            <Link href={`/work/${row.kind}/${row.id}`} prefetch={false} className="font-medium hover:underline">
              {words(row.kind)}
            </Link>
            <div className="font-mono text-xs text-muted-foreground">{row.commit.slice(0, 7)}</div>
          </Cell>
          {team ? (
            <Cell>
              <Link href={`/customers/${row.team_id}`} prefetch={false} className="hover:underline">
                {row.team}
              </Link>
            </Cell>
          ) : null}
          <Cell>
            {row.project}
            {row.environment ? <div className="text-xs text-muted-foreground">{row.environment}</div> : null}
          </Cell>
          <Cell>
            <WorkStatus work={row} />
          </Cell>
          <Cell className="max-w-md min-w-48">
            {row.error ?? <span className="text-muted-foreground">—</span>}
            {row.error_code ? <div className="font-mono text-xs text-muted-foreground">{row.error_code}</div> : null}
          </Cell>
          <Cell>
            <Time at={row.created_at} />
          </Cell>
        </tr>
      ))}
    </Table>
  )
}

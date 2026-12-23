import Link from 'next/link'

import { PageHeader } from '@/components/app/page-header'
import { ErrorState, Notice } from '@/components/app/states'
import { Button } from '@/components/ui/button'
import { detailText } from '@/lib/audit'
import { Cell, Table } from '~/components/table'
import { Time } from '~/components/time'
import { get, type Schemas } from '~/lib/api'
import { words } from '~/lib/text'

export const metadata = { title: 'Log' }

export default async function LogPage({ searchParams }: { searchParams: Promise<{ before?: string }> }) {
  const { before } = await searchParams
  const query = new URLSearchParams(before ? { before } : {})
  const [found, check] = await Promise.all([
    get<Schemas['StaffLog']>(`/log?${query}`),
    get<Schemas['LogCheck']>('/log/check')
  ])
  if (!found.ok) return <ErrorState failure={found} />
  return (
    <>
      <PageHeader title="Log" description="Everything staff did, and every customer somebody opened." />
      {check.ok ? (
        check.data.intact ? (
          <Notice tone="success" title="Nobody changed this log">
            Every entry holds the fingerprint of the one before it, and all of them fit.
          </Notice>
        ) : (
          <Notice tone="warning" title="This log was changed">
            Entry {check.data.first_changed} is not as it was written, or one before it is gone.
          </Notice>
        )
      ) : null}
      <Table label="Log" head={['When', 'Who', 'What', 'Customer', 'Why', 'Details']} empty="Nothing happened yet.">
        {found.data.entries.map((entry) => (
          <tr key={entry.id}>
            <Cell>
              <Time at={entry.created_at} />
            </Cell>
            <Cell className="font-medium">{entry.staff ?? 'On the server'}</Cell>
            <Cell>{words(entry.action)}</Cell>
            <Cell>
              {entry.team_id ? (
                <Link href={`/customers/${entry.team_id}`} prefetch={false} className="hover:underline">
                  {entry.team_name}
                </Link>
              ) : (
                '—'
              )}
            </Cell>
            <Cell className="max-w-xs">{entry.reason ?? '—'}</Cell>
            <Cell className="max-w-sm text-muted-foreground">{detailText(entry.details) || '—'}</Cell>
          </tr>
        ))}
      </Table>
      {found.data.next ? (
        <Button asChild variant="outline">
          <Link href={`/log?${new URLSearchParams({ before: found.data.next })}`}>Older</Link>
        </Button>
      ) : null}
    </>
  )
}

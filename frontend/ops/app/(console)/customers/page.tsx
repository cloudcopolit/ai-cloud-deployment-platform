import Form from 'next/form'
import Link from 'next/link'

import { PageHeader } from '@/components/app/page-header'
import { ErrorState } from '@/components/app/states'
import { StatusBadge } from '@/components/app/status-badge'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Cell, Table } from '~/components/table'
import { Time } from '~/components/time'
import { get, type Schemas } from '~/lib/api'

export const metadata = { title: 'Customers' }

export default async function CustomersPage({ searchParams }: { searchParams: Promise<{ search?: string; before?: string }> }) {
  const asked = await searchParams
  const query = new URLSearchParams()
  if (asked.search) query.set('search', asked.search)
  if (asked.before) query.set('before', asked.before)
  const found = await get<Schemas['CustomerPage']>(`/customers?${query}`)
  const more = new URLSearchParams(asked.search ? { search: asked.search } : {})
  if (found.ok && found.data.next) more.set('before', found.data.next)
  return (
    <>
      <PageHeader title="Customers" description="Teams, newest first." />
      <Form action="/customers" className="flex max-w-lg gap-2">
        <Input
          name="search"
          type="search"
          aria-label="Search customers"
          placeholder="Team, or the name, email or GitHub login of a member"
          defaultValue={asked.search}
        />
        <Button type="submit" variant="outline" size="lg">
          Search
        </Button>
      </Form>
      {found.ok ? (
        <>
          <Table
            label="Customers"
            head={['Team', 'Plan', '#Members', '#Projects', '#Live', 'Last work', 'Since']}
            empty={asked.search ? 'No team fits this search.' : 'There are no customers yet.'}
          >
            {found.data.customers.map((team) => (
              <tr key={team.id}>
                <Cell>
                  {/* opening a customer is noted, so it must not happen by hovering */}
                  <Link href={`/customers/${team.id}`} prefetch={false} className="font-medium hover:underline">
                    {team.name}
                  </Link>{' '}
                  {team.paused ? <StatusBadge tone="warn" label="Paused" /> : null}
                </Cell>
                <Cell>{team.plan ?? '—'}</Cell>
                <Cell number>{team.members}</Cell>
                <Cell number>{team.projects}</Cell>
                <Cell number>{team.live_environments}</Cell>
                <Cell>
                  <Time at={team.last_work_at} />
                </Cell>
                <Cell>
                  <Time at={team.created_at} />
                </Cell>
              </tr>
            ))}
          </Table>
          {found.data.next ? (
            <Button asChild variant="outline">
              <Link href={`/customers?${more}`}>Older</Link>
            </Button>
          ) : null}
        </>
      ) : (
        <ErrorState failure={found} />
      )}
    </>
  )
}

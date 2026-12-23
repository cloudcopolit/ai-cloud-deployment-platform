import { PageHeader } from '@/components/app/page-header'
import { ErrorState } from '@/components/app/states'
import { Decide } from '~/components/action'
import { Cell, Table } from '~/components/table'
import { Time } from '~/components/time'
import { get, type Schemas } from '~/lib/api'
import { words } from '~/lib/text'

export const metadata = { title: 'Second person' }

export default async function ChangesPage() {
  const found = await get<Schemas['ChangeRead'][]>('/changes')
  return (
    <>
      <PageHeader title="Second person" description="Some changes only happen when somebody else agrees. They wait for seven days." />
      {found.ok ? (
        <Table label="Changes" head={['Change', 'Why', 'Asked for by', 'State', '']} empty="Nobody asked for such a change.">
          {found.data.map((change) => (
            <tr key={change.id}>
              <Cell className="font-medium">{change.text}</Cell>
              <Cell className="max-w-sm">{change.reason}</Cell>
              <Cell>
                {change.asked_by}, <Time at={change.created_at} />
              </Cell>
              <Cell>
                {words(change.status)}
                {change.decided_by ? <div className="text-xs text-muted-foreground">by {change.decided_by}</div> : null}
              </Cell>
              <Cell>{change.may_decide ? <Decide changeId={change.id} /> : null}</Cell>
            </tr>
          ))}
        </Table>
      ) : (
        <ErrorState failure={found} />
      )}
    </>
  )
}

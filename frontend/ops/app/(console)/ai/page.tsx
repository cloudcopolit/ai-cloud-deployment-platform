import { PageHeader } from '@/components/app/page-header'
import { ErrorState } from '@/components/app/states'
import { AiByDay } from '~/components/charts'
import { formatDuration, formatUsd } from '@/lib/format'
import { Cell, Figure, Figures, Section, Table } from '~/components/table'
import { Time } from '~/components/time'
import { get, type Schemas } from '~/lib/api'
import { count, words } from '~/lib/text'

export const metadata = { title: 'Language models' }

type Use = Schemas['AiUse']
const usd = (use: Use) => (use.usd === null ? 'No price set' : formatUsd(use.usd))

export default async function AiPage() {
  const found = await get<Schemas['AiRead']>('/ai?days=30')
  if (!found.ok) return <ErrorState failure={found} />
  const { total, by_model, by_task, by_team, failures } = found.data
  return (
    <>
      <PageHeader title="Language models" description={`The last ${found.data.days} days. Prompts and answers are not kept.`} />
      <Figures label="Use">
        <Figure name="Cost" value={usd(total)} />
        <Figure name="Calls" value={count.format(total.calls)} note={`${count.format(total.failed)} did not work`} />
        <Figure name="Tokens in" value={count.format(total.input_tokens)} />
        <Figure name="Tokens out" value={count.format(total.output_tokens)} />
      </Figures>
      <Section title="Day by day">
        <AiByDay days={found.data.days} rows={found.data.by_day} />
      </Section>
      <UseTable title="By model" rows={by_model} />
      <UseTable title="By task" rows={by_task} />
      <UseTable title="By customer" rows={by_team} />
      <Section title="What did not work">
        <Table label="What did not work" head={['Provider', 'Problem', '#Calls', 'Last']} empty="Every call worked.">
          {failures.map((failure) => (
            <tr key={`${failure.provider}-${failure.outcome}`}>
              <Cell className="font-medium">{failure.provider}</Cell>
              <Cell>{words(failure.outcome)}</Cell>
              <Cell number>{count.format(failure.calls)}</Cell>
              <Cell>
                <Time at={failure.last_at} />
              </Cell>
            </tr>
          ))}
        </Table>
      </Section>
    </>
  )
}

function UseTable({ title, rows }: { title: string; rows: Use[] }) {
  return (
    <Section title={title}>
      <Table
        label={title}
        head={['Name', '#Cost', '#Calls', '#Did not work', '#Tokens in', '#Tokens out', '#Takes']}
        empty="No calls."
      >
        {rows.map((row) => (
          <tr key={row.name}>
            <Cell className="font-medium">{row.name}</Cell>
            <Cell number>{usd(row)}</Cell>
            <Cell number>{count.format(row.calls)}</Cell>
            <Cell number>{count.format(row.failed)}</Cell>
            <Cell number>{count.format(row.input_tokens)}</Cell>
            <Cell number>{count.format(row.output_tokens)}</Cell>
            <Cell number>{formatDuration(row.average_ms)}</Cell>
          </tr>
        ))}
      </Table>
    </Section>
  )
}

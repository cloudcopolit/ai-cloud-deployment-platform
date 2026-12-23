import { useState } from 'react'

import { ConfirmAction } from '@/components/app/confirm-action'
import { DataTable } from '@/components/app/data-table'
import { Field } from '@/components/app/field'
import { ErrorState } from '@/components/app/states'
import { Time } from '@/components/app/time'
import { Panel } from '@/components/deployments/panel'
import { Button } from '@/components/ui/button'
import { Select } from '@/components/ui/select'
import { SupportSchema, type Support, type Team } from '@/lib/api/schemas'
import { useChange } from './use-change'

const SPANS = [
  { hours: 1, label: 'One hour' },
  { hours: 24, label: 'One day' },
  { hours: 72, label: 'Three days' }
]

/** An owner lets CloudPilot's staff look, for a while, and sees who did (ADR-075). */
export function SupportPanel({ team, support }: { team: Team; support: Support }) {
  const [hours, setHours] = useState(24)
  const { busy, failure, change } = useChange()
  const path = `/teams/${team.id}/support`

  return (
    <Panel
      title="Let CloudPilot’s support look"
      description="Nobody of CloudPilot can open your pages. When you ask us for help, you can allow it for a while."
    >
      <p className="max-w-prose text-sm text-muted-foreground">
        They see what a viewer sees, for half an hour at a time. They can change nothing, and they never see values of variables,
        lines of your logs, or invoices. You get an e-mail with each visit.
      </p>
      {support.until ? (
        <div className="flex flex-wrap items-center justify-between gap-4 rounded-lg border border-info/50 px-4 py-3 text-sm">
          <p>
            <span className="font-medium">
              Allowed until <Time at={support.until} show="exact" />
            </span>
            {support.given_by ? <span className="text-muted-foreground"> by {support.given_by}</span> : null}
          </p>
          <ConfirmAction
            strength="ask"
            title="End it now?"
            consequences={<p>A visit that goes on ends at once. You can allow it again at any time.</p>}
            confirm="End it"
            cancel="Leave it"
            working="Ending…"
            onConfirm={async () => {
              if (!(await change('DELETE', path, SupportSchema))) return 'It did not work. The page says why.'
            }}
          >
            <Button variant="outline" disabled={busy}>
              End it now…
            </Button>
          </ConfirmAction>
        </div>
      ) : (
        <form
          className="flex flex-wrap items-end gap-3"
          onSubmit={(event) => {
            event.preventDefault()
            void change('PUT', path, SupportSchema, { hours })
          }}
        >
          <Field label="For how long" className="w-44">
            {(control) => (
              <Select {...control} value={hours} onChange={(event) => setHours(Number(event.target.value))}>
                {SPANS.map((span) => (
                  <option key={span.hours} value={span.hours}>
                    {span.label}
                  </option>
                ))}
              </Select>
            )}
          </Field>
          <Button type="submit" variant="outline" disabled={busy}>
            Allow
          </Button>
        </form>
      )}
      {failure ? <ErrorState failure={failure} /> : null}
      {support.visits.length ? (
        <DataTable
          caption="Visits of CloudPilot’s support"
          rows={support.visits}
          rowKey={(visit) => visit.opened_at}
          wide
          empty={null}
          columns={[
            { id: 'who', header: 'Who', lead: true, cell: (v) => <span className="font-medium">{v.staff_login}</span> },
            { id: 'when', header: 'When', cell: (v) => <Time at={v.opened_at} show="exact" /> },
            { id: 'until', header: 'Until', cell: (v) => <Time at={v.ended_at ?? v.expires_at} show="exact" /> },
            { id: 'why', header: 'Why', cell: (v) => <span className="break-words">{v.reason}</span> }
          ]}
        />
      ) : null}
    </Panel>
  )
}

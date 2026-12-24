'use client'

import { useState } from 'react'
import Link from '@/components/app/link'
import { useRouter } from 'next/navigation'
import { Check, CircleDashed } from 'lucide-react'

import { ConfirmAction } from '@/components/app/confirm-action'
import { Notice } from '@/components/app/states'
import { Button } from '@/components/ui/button'
import { apiFetch } from '@/lib/api/client'
import { ClosedSchema, type Closing, type Team } from '@/lib/api/schemas'
import { dayName, formatMoney } from '@/lib/billing'
import { loadPage } from '@/lib/load-page'

function Step({ done, title, children }: { done: boolean; title: string; children: React.ReactNode }) {
  const Mark = done ? Check : CircleDashed
  return (
    <li className="flex gap-3 rounded-xl border p-4">
      <Mark className={`mt-0.5 size-4 shrink-0 ${done ? 'text-success' : 'text-warning'}`} aria-hidden />
      <div className="min-w-0 space-y-2 text-sm">
        <h2 className="font-medium">
          {title}
          <span className="sr-only">{done ? ' (done)' : ' (to do)'}</span>
        </h2>
        <div className="space-y-2 text-muted-foreground">{children}</div>
      </div>
    </li>
  )
}

/** What has to go first, what goes with the team, and the button. */
export function CloseTeam({ team, closing }: { team: Team; closing: Closing }) {
  const router = useRouter()
  const [last, setLast] = useState<string | null>(null)
  const { still_there: running, open_invoices: open } = closing
  const ready = running.length === 0 && open.length === 0

  async function close(): Promise<string | void> {
    const answer = await apiFetch(`/teams/${team.id}/close`, ClosedSchema, { method: 'POST', body: { name: team.name } })
    if (!answer.ok) return answer.message
    if (answer.data.closed) {
      loadPage('/dashboard')
      return
    }
    setLast(answer.data.invoice_id ?? null)
    router.refresh()
  }

  const connections = [
    closing.aws_accounts.length ? `the AWS account ${closing.aws_accounts.join(', ')}` : null,
    closing.servers.length ? `the server ${closing.servers.join(', ')}` : null
  ].filter(Boolean)
  return (
    <div className="max-w-3xl space-y-6">
      {last ? (
        <Notice title="There is a last invoice">
          It covers the days until yesterday.{' '}
          <Link href={`/team/${team.id}/invoices/${last}`} className="underline underline-offset-4">
            Pay it
          </Link>
          , then come back and close the team.
        </Notice>
      ) : null}
      <ol className="space-y-3">
        <Step done={running.length === 0} title={running.length ? 'Something still runs' : 'Nothing runs any more'}>
          {running.length ? (
            <>
              <p>
                Destroy each of these, or detach it: then it goes on in your own account or on your own server, and nobody but you
                looks after it.
              </p>
              <ul className="space-y-1">
                {running.map((one) => (
                  <li key={one.environment_id}>
                    <Link
                      href={`/projects/${one.project_id}/environments/${one.environment_id}`}
                      className="text-foreground underline underline-offset-4"
                    >
                      {one.project} / {one.environment}
                    </Link>
                    {one.moving ? ', and a deployment is on its way' : ''}
                  </li>
                ))}
              </ul>
            </>
          ) : (
            <p>What you detached goes on without CloudPilot.</p>
          )}
        </Step>
        <Step done={open.length === 0} title={open.length ? 'An invoice is open' : 'No invoice is open'}>
          {open.length ? (
            <ul className="space-y-1">
              {open.map((invoice) => (
                <li key={invoice.id}>
                  <Link href={`/team/${team.id}/invoices/${invoice.id}`} className="text-foreground underline underline-offset-4">
                    {invoice.name}
                  </Link>
                  , {formatMoney(invoice.total, invoice.currency)}, to be paid until {dayName(invoice.due_at)}
                </li>
              ))}
            </ul>
          ) : (
            <p>If the last days cost something, the button below writes the last invoice first.</p>
          )}
        </Step>
      </ol>
      <section aria-labelledby="then" className="space-y-2 text-sm">
        <h2 id="then" className="text-lg font-semibold">
          What closing means
        </h2>
        <ul className="list-disc space-y-1.5 ps-5 text-muted-foreground">
          <li>
            All {team.member_count === 1 ? 'your' : 'members’'} access to the team ends at once, with every API token. This cannot
            be undone.
          </li>
          {connections.length ? (
            <li>
              CloudPilot forgets {connections.join(' and ')}. In AWS, delete the CloudPilot stack yourself, unless something you
              detached still runs there: its roles need a policy of that stack.
            </li>
          ) : null}
          <li>Nobody can open the projects any more. After 30 days we delete reports, designs and settings.</li>
          <li>We keep the invoices, because the law asks for them, and the activity log, which proves who approved what.</li>
        </ul>
      </section>
      <ConfirmAction
        strength="type"
        phrase={team.name}
        title={`Close ${team.name}?`}
        consequences={<p>Everybody loses access to this team at once. This cannot be undone.</p>}
        confirm="Close the team"
        cancel="Keep the team"
        working="Closing…"
        onConfirm={close}
      >
        <Button variant="destructive" disabled={!ready}>
          Close {team.name}…
        </Button>
      </ConfirmAction>
    </div>
  )
}

'use client'

import { useId, useState } from 'react'
import { CheckCircle2, LockKeyhole, OctagonX, ShieldAlert } from 'lucide-react'

import { ConfirmAction } from '@/components/app/confirm-action'
import { CopyButton } from '@/components/app/copy-button'
import { CheckboxField } from '@/components/app/field'
import { MoneyChange } from '@/components/app/money'
import { Person } from '@/components/app/person'
import { Time } from '@/components/app/time'
import { Written } from '@/components/app/written'
import { ChangeCounts } from '@/components/deployments/plan-changes'
import { Button } from '@/components/ui/button'
import type { Deployment } from '@/lib/api/schemas'
import { countChanges, type Changes } from '@/lib/deployments/changes'
import { may } from '@/lib/permissions'
import { useText } from '#text'

export type Decide = (decision: 'APPROVED' | 'REJECTED', reason: string | null) => Promise<string | void>

function Row({ label, children, ...rest }: { label: string; children: React.ReactNode } & React.ComponentProps<'div'>) {
  return (
    <div className="flex min-h-6 items-center justify-between gap-4 text-sm" {...rest}>
      <dt className="shrink-0 text-muted-foreground">{label}</dt>
      <dd className="min-w-0 text-end">{children}</dd>
    </div>
  )
}

/** Who decided, when and in which words. Stands where the buttons stood. */
function Decided({ approval }: { approval: NonNullable<Deployment['approval']> }) {
  const t = useText()
  const approved = approval.status === 'APPROVED'
  return (
    <div className="space-y-3">
      <dl className="space-y-2">
        <Row label={t('By')}>
          <Person actor={approval.by} />
        </Row>
        <Row label={t('On')}>
          <Time at={approval.decided_at} show="exact" />
        </Row>
        {approval.expires_at && approved ? (
          <Row label={t('Valid until')}>
            <Time at={approval.expires_at} show="exact" />
          </Row>
        ) : null}
      </dl>
      {approval.reason ? (
        <blockquote className="border-s-2 ps-3 text-sm">
          <span className="block text-xs text-muted-foreground">{t('Reason')}</span>
          <Written text={approval.reason} />
        </blockquote>
      ) : null}
    </div>
  )
}

/**
 * The decision, bound to the hash of this plan. It repeats what is at stake, so that nobody
 * presses "Approve" on numbers they have not seen. The rules stay with the API.
 */
export function DecisionPanel({
  deployment: d,
  changes,
  decide,
  start
}: {
  deployment: Deployment
  changes: Changes
  decide: Decide
  start: () => Promise<string | void>
}) {
  const t = useText()
  const title = useId()
  const [read, setRead] = useState(false)
  const [loss, setLoss] = useState(false)
  const [busy, setBusy] = useState('')
  const [error, setError] = useState<string>()
  const counts = countChanges(changes)
  const deletesData = changes.dangerous.filter((change) => change.loss?.impact === 'data')
  const production = d.environment.size === 'production'
  const approval = d.approval?.plan_hash === d.plan_hash ? d.approval : null
  const decided = approval?.status === 'APPROVED' || approval?.status === 'REJECTED' ? approval : null
  // why a standing approval did not count this time
  const why = d.steps.find((step) => step.step_type === 'APPROVAL')?.output_data?.needs_a_person

  async function run(name: string, work: () => Promise<string | void>) {
    setBusy(name)
    setError(undefined)
    const problem = await work()
    setBusy('')
    if (problem) setError(problem)
  }

  return (
    <section aria-labelledby={title} className="overflow-hidden rounded-xl border border-border-strong bg-card">
      {production ? (
        <p className="flex items-center gap-2 bg-foreground px-4 py-2 text-sm font-semibold text-background">
          <ShieldAlert className="size-4" aria-hidden /> {t('Production')}
        </p>
      ) : null}
      <div className="space-y-4 p-4">
        <h2 id={title} className="flex items-center gap-2 text-base font-semibold">
          {decided?.status === 'APPROVED' ? <CheckCircle2 className="size-5 text-success" aria-hidden /> : null}
          {decided?.status === 'REJECTED' ? <OctagonX className="size-5 text-destructive" aria-hidden /> : null}
          {decided
            ? decided.status === 'APPROVED'
              ? t('This plan is approved')
              : t('This plan was rejected')
            : t('Release to {environment}?', { environment: d.environment.name })}
        </h2>
        <ChangeCounts counts={counts} />
        {typeof why === 'string' && !decided ? <Written as="p" text={t.known(why)} className="text-sm" /> : null}
        <dl className="space-y-2">
          {changes.exposed.length ? <Row label={t('Open to the internet')}>{changes.exposed.length}</Row> : null}
          {d.cost_estimate ? (
            <Row label={t('Price a month')}>
              <MoneyChange usd={d.cost_estimate.monthly_change} />
            </Row>
          ) : null}
          <Row label={t('Requested by')}>
            <Person actor={d.requested_by} />
          </Row>
          <Row label={t('Plan')}>
            <span className="inline-flex items-center gap-1">
              <code dir="ltr" className="font-mono text-xs">
                {d.plan_hash?.slice(0, 12)}
              </code>
              <CopyButton text={d.plan_hash ?? ''} what={t('the full fingerprint of the plan')} />
            </span>
          </Row>
        </dl>

        {decided ? (
          <div className="space-y-4 border-t pt-4">
            <Decided approval={decided} />
            {decided.status === 'APPROVED' && may(d, 'deploy') ? (
              <Button className="w-full" size="lg" disabled={busy !== ''} onClick={() => void run('start', start)}>
                {busy ? t('Starting…') : t('Deploy to {environment}', { environment: d.environment.name })}
              </Button>
            ) : null}
          </div>
        ) : d.your_decision === 'second_person' ? (
          <p className="flex gap-2 border-t pt-4 text-sm">
            <LockKeyhole className="mt-0.5 size-4 shrink-0 text-muted-foreground" aria-hidden />
            {t('You asked for this release, and {environment} needs two people. Somebody else has to approve it.', {
              environment: d.environment.name
            })}
          </p>
        ) : d.your_decision === 'second_factor' ? (
          <p className="flex gap-2 border-t pt-4 text-sm">
            <LockKeyhole className="mt-0.5 size-4 shrink-0 text-muted-foreground" aria-hidden />
            {t(
              '{environment} takes approvals only from people who signed in with a second factor. Turn on two-factor authentication at GitHub or GitLab, then sign out here and in again.',
              { environment: d.environment.name }
            )}
          </p>
        ) : d.your_decision !== 'allowed' ? (
          <p className="flex gap-2 border-t pt-4 text-sm">
            <LockKeyhole className="mt-0.5 size-4 shrink-0 text-muted-foreground" aria-hidden />
            {t('Your role does not approve plans. An approver, admin or owner of the team can.')}
          </p>
        ) : (
          <div className="space-y-3 border-t pt-4">
            {deletesData.length ? (
              <CheckboxField checked={loss} onChange={(event) => setLoss(event.target.checked)}>
                {t('I know that data is deleted: {what}.', {
                  what: t.list(deletesData.map((change) => t.known(change.title).toLowerCase()))
                })}
              </CheckboxField>
            ) : null}
            <CheckboxField checked={read} onChange={(event) => setRead(event.target.checked)}>
              {t('I read the changes, the price and the rules.')}
            </CheckboxField>
            <div className="grid grid-cols-[1fr_auto] gap-2">
              <Button
                size="lg"
                disabled={!read || (deletesData.length > 0 && !loss) || busy !== ''}
                onClick={() => void run('approve', () => decide('APPROVED', null))}
              >
                {busy ? t('Approving…') : production ? t('Approve for production') : t('Approve')}
              </Button>
              <ConfirmAction
                strength="reason"
                title={t('Reject this plan')}
                consequences={
                  <p>{t('Nothing is changed. The person who asked sees your reason, and it stays in the audit log.')}</p>
                }
                reasonLabel={t('Why?')}
                confirm={t('Reject')}
                cancel={t('Go back')}
                working={t('Rejecting…')}
                onConfirm={(reason) => decide('REJECTED', reason)}
              >
                <Button size="lg" variant="outline" disabled={busy !== ''}>
                  {t('Reject…')}
                </Button>
              </ConfirmAction>
            </div>
            <p className="text-xs text-muted-foreground">
              {t('You approve exactly this plan. If anything in it changes, the approval no longer counts.')}
            </p>
          </div>
        )}
        {error ? (
          <div role="alert">
            <Written as="p" text={t.known(error)} className="text-sm text-destructive" />
          </div>
        ) : null}
      </div>
    </section>
  )
}

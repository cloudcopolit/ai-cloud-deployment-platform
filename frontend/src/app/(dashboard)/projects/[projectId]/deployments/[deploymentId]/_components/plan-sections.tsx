import { Check, Globe, X } from 'lucide-react'

import { DataTable } from '@/components/app/data-table'
import { Disclosure } from '@/components/app/disclosure'
import { Money, MoneyChange } from '@/components/app/money'
import { Person } from '@/components/app/person'
import { Time } from '@/components/app/time'
import { Written } from '@/components/app/written'
import { ChangeList, DangerousChanges, RoutineChanges } from '@/components/deployments/plan-changes'
import type { AuditEntry, Deployment } from '@/lib/api/schemas'
import { actionText } from '@/lib/audit'
import { ruleText, type Changes } from '@/lib/deployments/changes'
import type { Say } from '@/lib/text/say'
import { useText } from '#text'

type Part = { id: string; title: string; body: React.ReactNode }

function Exposed({ deployment: d }: { deployment: Deployment }) {
  const t = useText()
  const open = d.services.filter((service) => service.path !== null)
  return (
    <div className="flex gap-3 rounded-xl border p-4">
      <Globe className="mt-0.5 size-5 shrink-0 text-muted-foreground" aria-hidden />
      <div className="min-w-0 space-y-1.5">
        <p className="text-base">
          {t.rich('Everybody can open {address}.', {
            address: d.domain ? (
              <span dir="ltr" className="font-mono text-[0.9375rem] break-all">
                https://{d.domain}
              </span>
            ) : (
              t('the address of this environment')
            )
          })}
        </p>
        <ul className="text-sm text-muted-foreground">
          {d.site ? <li>{t('The files of the site')}</li> : null}
          {open.map((service) => (
            <li key={service.name}>
              {t.rich('{path} leads to the service {service}', {
                path: (
                  <code dir="ltr" className="font-mono text-foreground">
                    {service.path}
                  </code>
                ),
                service: <bdi>{service.name}</bdi>
              })}
            </li>
          ))}
        </ul>
        <p className="text-sm text-muted-foreground">
          {t('The database, the cache and services without a path accept no connection from the internet.')}
        </p>
      </div>
    </div>
  )
}

function Price({ deployment: d }: { deployment: Deployment }) {
  const t = useText()
  const cost = d.cost_estimate
  if (!cost) return null
  const everything = Math.abs(cost.monthly_change - cost.monthly_total) < 0.005
  return (
    <div className="space-y-3">
      <p className="text-base">
        {t.rich('{amount} a month, paid to AWS.', { amount: <Money usd={cost.monthly_total} className="font-semibold" /> })}{' '}
        {everything
          ? t('Everything in this environment is new.')
          : t.rich('That is {change} compared with now.', { change: <MoneyChange usd={cost.monthly_change} /> })}{' '}
        {d.monthly_budget_usd ? t.rich('Your budget is {amount}.', { amount: <Money usd={d.monthly_budget_usd} /> }) : null}
      </p>
      <Disclosure title={t('How it adds up')} count={t('{count} parts', { count: cost.lines.length })}>
        <DataTable
          caption={t('Parts of the price')}
          rows={cost.lines}
          rowKey={(line) => line.item}
          empty={null}
          columns={[
            { id: 'item', header: t('Part'), lead: true, cell: (line) => <Written text={line.item} className="font-medium" /> },
            {
              id: 'basis',
              header: t('Calculated from'),
              cell: (line) => <Written text={line.basis} className="text-muted-foreground" />
            },
            { id: 'usd', header: t('A month'), align: 'end', cell: (line) => <Money usd={line.monthly_usd} /> }
          ]}
        />
        <p className="pt-2 text-xs text-muted-foreground">
          {t('AWS price list as of {day}, 730 hours a month. Traffic above the free tier is extra.', { day: cost.pricing_as_of })}
        </p>
      </Disclosure>
    </div>
  )
}

function Rules({ deployment: d }: { deployment: Deployment }) {
  const t = useText()
  const rules = d.policy_results ?? []
  const broken = rules.filter((rule) => !rule.passed)
  const list = (shown: typeof rules) => (
    <ul className="space-y-1.5 text-sm">
      {shown.map((rule) => {
        const Mark = rule.passed ? Check : X
        return (
          <li key={rule.id} className="flex gap-2">
            <Mark
              className={rule.passed ? 'mt-0.5 size-4 shrink-0 text-success' : 'mt-0.5 size-4 shrink-0 text-destructive'}
              aria-hidden
            />
            <span>
              <span className="sr-only">{rule.passed ? t('Kept:') : t('Broken:')} </span>
              <Written text={ruleText(rule.message, d.plan_summary?.resources ?? [], t)} />
            </span>
          </li>
        )
      })}
    </ul>
  )
  return (
    <div className="space-y-2">
      <p className="text-base">
        {broken.length
          ? t('{broken} of {all} rules are broken. The plan cannot be approved.', { broken: broken.length, all: rules.length })
          : t('All {count} rules are kept.', { count: rules.length })}
      </p>
      {broken.length ? list(broken) : null}
      <Disclosure title={t('Every rule')}>{list(rules)}</Disclosure>
    </div>
  )
}

export function AuditTrail({ entries }: { entries: AuditEntry[] }) {
  const t = useText()
  return (
    <div className="space-y-2">
      <DataTable
        caption={t('Audit trail of this deployment')}
        rows={entries}
        rowKey={(entry) => entry.id}
        empty={<p className="text-sm text-muted-foreground">{t('You may not see who did what here.')}</p>}
        columns={[
          {
            id: 'action',
            header: t('What'),
            lead: true,
            cell: (entry) => <span className="font-medium">{t.known(actionText(entry.action))}</span>
          },
          { id: 'actor', header: t('Who'), cell: (entry) => <Person actor={entry.actor} /> },
          { id: 'at', header: t('When'), cell: (entry) => <Time at={entry.created_at} show="exact" /> },
          {
            id: 'plan',
            header: t('Plan'),
            cell: (entry) => (
              <code dir="ltr" className="font-mono text-xs text-muted-foreground">
                {entry.plan_hash?.slice(0, 12) ?? '—'}
              </code>
            )
          }
        ]}
      />
      <p className="text-xs text-muted-foreground">
        {t('Entries are chained by hash: none can be changed or removed later without breaking the chain.')}
      </p>
    </div>
  )
}

/** What somebody has to have read before they decide. */
export function dangerParts(d: Deployment, changes: Changes, t: Say): Part[] {
  const parts: Part[] = []
  if (changes.dangerous.length || changes.routine.length)
    parts.push({
      id: 'danger',
      title: t('Removed and replaced'),
      body: (
        <div className="space-y-2">
          {changes.dangerous.length ? (
            <DangerousChanges changes={changes.dangerous} />
          ) : (
            <p className="text-base">{t('Nothing that people would notice.')}</p>
          )}
          <RoutineChanges changes={changes.routine} />
        </div>
      )
    })
  if (changes.exposed.length) parts.push({ id: 'exposed', title: t('Open to the internet'), body: <Exposed deployment={d} /> })
  return parts
}

/** The rest of the plan, in the order of what people ask next. */
export function detailParts(d: Deployment, changes: Changes, t: Say): Part[] {
  const others = [...changes.exposed, ...changes.changed, ...changes.added]
  return [
    {
      id: 'changed',
      title: t('Changed and new'),
      body: others.length ? (
        <ChangeList changes={others} label={t('Changed and new resources')} />
      ) : (
        <p className="text-base">{t('Only the version of the application changes.')}</p>
      )
    },
    ...(d.cost_estimate && !d.server_id ? [{ id: 'price', title: t('Price'), body: <Price deployment={d} /> }] : []),
    ...(d.policy_results ? [{ id: 'rules', title: t('Rules'), body: <Rules deployment={d} /> }] : [])
  ]
}

'use client'

import { useEffect, useState } from 'react'

import { NumberField } from '@/components/app/field'
import { Rolling } from '@/components/app/rolling'
import { ErrorState } from '@/components/app/states'
import { apiFetch } from '@/lib/api/client'
import type { ApiFailure } from '@/lib/api/result'
import { PlanEstimateSchema, type PlanEstimate } from '@/lib/api/schemas'
import { formatMoney } from '@/lib/billing'
import type { Plain } from '@/lib/text/say'
import { cn } from '@/lib/utils'
import { useText } from '#text'
import { isWhole, LIMITS, queryOf, START, type Usage } from './usage'

const FIELDS: { key: keyof Usage; label: Plain; hint?: Plain }[] = [
  { key: 'projects', label: 'Projects that run' },
  { key: 'environments', label: 'Environments in each', hint: 'Copies for pull requests do not count.' },
  { key: 'aws_usd', label: 'What AWS costs, in dollars a month', hint: 'Of all of them together. You see it before you deploy.' },
  { key: 'servers', label: 'Your own servers', hint: 'Connected with the agent.' }
]

// as on an invoice
const ORDER = ['PROJECT', 'PLACES', 'ENVIRONMENT', 'AWS_SHARE', 'SERVER']

/** Counted by the API, with the code that writes the invoices. */
export function Calculator({ first }: { first: PlanEstimate[] | null }) {
  const t = useText()
  const [usage, setUsage] = useState(START)
  const [found, setFound] = useState(first)
  const [failure, setFailure] = useState<ApiFailure | null>(null)
  const query = queryOf(usage)
  const whole = isWhole(usage)
  const [shown, setShown] = useState(first ? query : '')

  useEffect(() => {
    if (!whole || query === shown) return
    const stop = new AbortController()
    const timer = setTimeout(() => {
      void apiFetch(`/plans/estimate?${query}`, PlanEstimateSchema.array(), { signal: stop.signal })
        .then((answer) => {
          setFailure(answer.ok ? null : answer)
          if (!answer.ok) return
          setFound(answer.data)
          setShown(query)
        })
        .catch(() => undefined)
    }, 250)
    return () => {
      clearTimeout(timer)
      stop.abort()
    }
  }, [query, shown, whole])

  return (
    <div className="grid gap-6 rounded-xl border bg-card p-5 lg:grid-cols-[18rem_minmax(0,1fr)] lg:gap-10">
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-1">
        {FIELDS.map(({ key, label, hint }) => (
          <NumberField
            key={key}
            label={t(label)}
            hint={hint ? t(hint) : undefined}
            value={usage[key]}
            {...LIMITS[key]}
            onChange={(value) => setUsage((old) => ({ ...old, [key]: value }))}
          />
        ))}
      </div>
      <div className="min-w-0 space-y-3">
        {failure ? <ErrorState failure={failure} /> : null}
        {found ? <Result found={found} old={query !== shown} /> : null}
        {whole ? null : <p className="text-sm text-muted-foreground">{t('Fill in every number to see the new amounts.')}</p>}
      </div>
    </div>
  )
}

function Result({ found, old }: { found: PlanEstimate[]; old: boolean }) {
  const t = useText()
  const texts = new Map(found.flatMap((plan) => plan.lines.map((line) => [line.kind, line.text] as const)))
  const kinds = ORDER.flatMap((kind) => (texts.has(kind) ? [[kind, texts.get(kind) ?? ''] as const] : []))
  const small = found.filter((plan) => !plan.fits).map((plan) => t.known(plan.name))
  return (
    <div aria-live="polite" className={cn('space-y-3 transition-opacity', old && 'opacity-60')}>
      <table className="w-full text-sm">
        <caption className="sr-only">{t('What each plan costs a month for these numbers')}</caption>
        <thead>
          <tr className="border-b">
            <th scope="col" className="py-2 pe-3 text-start font-medium">
              {t('A month')}
            </th>
            {found.map((plan) => (
              <th key={plan.code} scope="col" className="py-2 ps-3 text-end font-medium">
                {t.known(plan.name)}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {kinds.map(([kind, text]) => (
            <tr key={kind} className="border-b">
              <th scope="row" className="py-2 pe-3 text-start font-normal text-muted-foreground">
                {t.known(text)}
              </th>
              {found.map((plan) => {
                const line = plan.lines.find((one) => one.kind === kind)
                return (
                  <td key={plan.code} className="py-2 ps-3 text-end whitespace-nowrap tabular-nums">
                    {line ? formatMoney(line.amount, plan.currency) : <span className="text-muted-foreground">—</span>}
                  </td>
                )
              })}
            </tr>
          ))}
          <tr>
            <th scope="row" className="py-3 pe-3 text-start font-semibold">
              {t('CloudPilot, together')}
            </th>
            {found.map((plan) => (
              <td key={plan.code} className="py-3 ps-3 text-end text-base font-semibold whitespace-nowrap tabular-nums">
                {plan.fits ? (
                  <Rolling value={Number(plan.total)} format={{ style: 'currency', currency: plan.currency }} />
                ) : (
                  t('Too small')
                )}
              </td>
            ))}
          </tr>
        </tbody>
      </table>
      {small.length ? (
        <p className="text-sm text-muted-foreground">
          {small.length === 1
            ? t('{plans} does not hold so many.', { plans: small[0] })
            : t('{plans} do not hold so many.', { plans: t.and(small) })}
        </p>
      ) : null}
      <p className="text-sm text-muted-foreground">
        {t('What you pay to AWS comes on top, on their own bill. Taxes are not in it.')}
      </p>
    </div>
  )
}

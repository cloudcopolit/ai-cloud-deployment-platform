'use client'

import { useState } from 'react'

import { Field } from '@/components/app/field'
import { StatusBadge } from '@/components/app/status-badge'
import { Button } from '@/components/ui/button'
import { Select } from '@/components/ui/select'
import type { DesignReasons } from '@/lib/api/schemas'
import { formatUsd } from '@/lib/format'
import { ranked, WEIGHT_WORDS, weightsOf } from './compare'

/** The ways CloudPilot can run this design today, scored by what matters to the reader. */
export function Comparison({ reasons }: { reasons: DesignReasons }) {
  const given = weightsOf(reasons.criteria)
  const [weights, setWeights] = useState(given)
  const changed = JSON.stringify(weights) !== JSON.stringify(given)
  const name = Object.fromEntries(reasons.criteria.map((criterion) => [criterion.id, criterion.name]))
  return (
    <div className="space-y-4">
      <fieldset className="rounded-xl border p-4">
        <legend className="px-1 text-sm font-medium">What matters to you</legend>
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
          {reasons.criteria.map((criterion) => (
            <Field key={criterion.id} label={criterion.name} hint={criterion.why}>
              {(control) => (
                <Select
                  {...control}
                  value={weights[criterion.id]}
                  onChange={(event) => setWeights({ ...weights, [criterion.id]: Number(event.target.value) })}
                >
                  {WEIGHT_WORDS.map((words, weight) => (
                    <option key={words} value={weight}>
                      {words}
                    </option>
                  ))}
                </Select>
              )}
            </Field>
          ))}
        </div>
        {changed ? (
          <Button variant="outline" size="sm" className="mt-3" onClick={() => setWeights(given)}>
            Back to our suggestion
          </Button>
        ) : null}
      </fieldset>
      <ol className="grid gap-4 lg:grid-cols-3" aria-live="polite">
        {ranked(reasons.options, weights).map(({ option, percent }, place) => (
          <li key={option.id} className="flex flex-col gap-3 rounded-xl border bg-card p-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h3 className="text-base font-semibold">{option.name}</h3>
              {place === 0 ? <StatusBadge tone="ok" label="Suits best" /> : null}
            </div>
            <div>
              <div className="h-1.5 rounded-full bg-muted" aria-hidden>
                <div className="h-1.5 rounded-full bg-foreground/70 transition-[width]" style={{ width: `${percent}%` }} />
              </div>
              <p className="mt-1 text-xs text-muted-foreground">Suits {percent}%</p>
            </div>
            <p className="text-sm">{option.summary}</p>
            <p>
              {option.monthly_usd === null ? null : (
                <>
                  <span className="text-xl font-semibold tabular-nums">{formatUsd(option.monthly_usd)}</span>
                  <span className="text-sm text-muted-foreground"> a month</span>
                </>
              )}
              <span className="block text-xs text-muted-foreground">{option.price_note}</span>
            </p>
            <dl className="mt-auto divide-y border-t text-sm">
              {option.scores.map((score) => (
                <div key={score.criterion} className="grid grid-cols-[1fr_auto] gap-x-3 py-2">
                  <dt className="font-medium">{name[score.criterion]}</dt>
                  <dd className="tabular-nums">{score.points} of 5</dd>
                  <dd className="col-span-2 text-xs text-muted-foreground">{score.why}</dd>
                </div>
              ))}
            </dl>
          </li>
        ))}
      </ol>
    </div>
  )
}

'use client'

import dynamic from 'next/dynamic'
import { useRef, useState } from 'react'

import { classes } from '@/lib/classes'
import { useSeen } from '@/lib/use-seen'
import { useText } from '#text'
import { StackLogo } from './logos'
import { minutes, PHASES, RUNS, seconds } from './measured'
import { Rolling } from '@/components/app/rolling'

const TimesChart = dynamic(() => import('./times-chart').then((file) => file.TimesChart), { ssr: false })

/** Three applications, and how long their first deployment took. */
export function Times() {
  const t = useText()
  const [at, setAt] = useState(1)
  const chart = useRef<HTMLDivElement>(null)
  const near = useSeen(chart, '300px')
  const run = RUNS[at]
  const whole = seconds(run)
  return (
    <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.7fr)]">
      <fieldset className="relative grid gap-2.5">
        <legend className="sr-only">{t('Pick an app')}</legend>
        {RUNS.map(({ id, name, about, logos }, i) => (
          <label
            key={id}
            className="relative grid cursor-pointer content-center gap-1 rounded-xl border px-5 py-4 transition-colors hover:border-border-strong has-checked:border-foreground has-checked:bg-accent has-focus-visible:outline-2 has-focus-visible:outline-offset-2 has-focus-visible:outline-ring"
          >
            <input type="radio" name="run" value={id} checked={i === at} onChange={() => setAt(i)} className="sr-only" />
            <span className="mb-1 flex gap-2.5">
              {logos.map((logo) => (
                <StackLogo key={logo} name={logo} className="size-6" />
              ))}
            </span>
            <span className="text-lg font-semibold">{t(name)}</span>
            <span className="text-[0.9375rem] text-muted-foreground">{t(about)}</span>
          </label>
        ))}
      </fieldset>
      <div className="rounded-xl border bg-card p-5 sm:p-6">
        <div className="flex flex-wrap gap-x-14 gap-y-4" aria-live="polite">
          <p>
            <span dir="ltr" className="block text-5xl leading-tight font-semibold tabular-nums rtl:text-end">
              <Rolling value={run.usd} format={{ style: 'currency', currency: 'USD', maximumFractionDigits: run.usd ? 2 : 0 }} />
            </span>
            <span className="text-[0.9375rem] text-muted-foreground">{t('a month')}</span>
          </p>
          <p>
            <span dir="ltr" className="block text-5xl leading-tight font-semibold tabular-nums rtl:text-end">
              <Rolling value={Math.floor(whole / 60)} />
              <Rolling value={whole % 60} prefix=":" format={{ minimumIntegerDigits: 2 }} />
            </span>
            <span className="text-[0.9375rem] text-muted-foreground">{t('minutes from build to live')}</span>
          </p>
        </div>
        <div ref={chart} aria-hidden className="mt-5 h-48">
          {near ? <TimesChart chosen={at} onChoose={setAt} /> : null}
        </div>
        <dl className="mt-3 flex flex-wrap gap-x-6 gap-y-1.5 text-sm">
          {PHASES.filter(({ key }) => run[key]).map(({ key, name, dot }) => (
            <div key={key} className="flex items-center gap-2">
              <span aria-hidden className={classes('size-2.5 rounded-xs', dot)} />
              <dt className="text-muted-foreground">{t(name)}</dt>
              <dd dir="ltr" className="tabular-nums">
                {minutes(run[key])}
              </dd>
            </div>
          ))}
        </dl>
      </div>
    </div>
  )
}

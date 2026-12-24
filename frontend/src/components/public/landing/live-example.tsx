'use client'

import { Check, LoaderCircle } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'

import { classes } from '@/lib/classes'
import { useStill } from '@/lib/use-still'
import { useText } from '#text'
import { ExampleBoard, type Moment } from './example-board'
import { EXAMPLE, minutes } from './measured'
import { Rolling } from './rolling'

const BEFORE = EXAMPLE.steps[0].seconds + EXAMPLE.steps[1].seconds
const ALL = EXAMPLE.steps.reduce((sum, step) => sum + step.seconds, 0)

/** The film after the approval: when, which moment begins, and what the clock of the real run said. */
const FILM: [ms: number, moment: Moment, clock: number][] = [
  [0, 1, BEFORE],
  [150, 1, 250],
  [700, 1, 400],
  [1250, 1, 560],
  [1800, 1, 700],
  [2350, 1, 840],
  [2900, 1, BEFORE + 798],
  [3300, 2, BEFORE + 798 + 72],
  [4700, 3, ALL - 40],
  [6200, 4, ALL]
]

/** The board, one approval, and what follows from it: a real run, shown faster. `button` is the look of
 *  a button of the product, put together on the server. */
export function LiveExample({ button }: { button: string }) {
  const t = useText()
  const still = useStill()
  const [now, setNow] = useState<Moment>(0)
  const [clock, setClock] = useState(BEFORE)
  const timers = useRef<ReturnType<typeof setTimeout>[]>([])
  const stop = () => timers.current.splice(0).forEach(clearTimeout)
  useEffect(() => stop, [])

  function show(moment: Moment, at: number) {
    setNow(moment)
    setClock(at)
  }
  function press() {
    stop()
    if (now) return show(0, BEFORE)
    if (still) return show(4, ALL)
    show(1, BEFORE)
    timers.current = FILM.slice(1).map(([ms, moment, at]) => setTimeout(() => show(moment, at), ms))
  }

  const status = now === 4 ? t('Your app is live') : now ? t('Working') : t('Waiting for you')
  return (
    <div
      data-moment={now === 4 ? 'live' : undefined}
      className="overflow-hidden rounded-xl border border-border-strong/60 bg-card"
    >
      <div className="flex items-center justify-between gap-4 border-b px-4 py-3 text-sm sm:px-5">
        <span dir="ltr" className="truncate font-mono text-muted-foreground">
          {EXAMPLE.repository}
        </span>
        <span role="status" className="flex shrink-0 items-center gap-2">
          <span
            aria-hidden
            className={classes('size-2.5 rounded-full', now === 4 ? 'bg-accent-strong' : now ? 'bg-info' : 'bg-warning')}
          />
          {status}
        </span>
      </div>
      <ExampleBoard now={now} className="h-[29rem] bg-background md:h-[27.5rem]" />
      <div className="grid items-center gap-x-10 gap-y-7 border-t p-5 sm:p-6 lg:grid-cols-[minmax(0,1.1fr)_minmax(0,1.5fr)_auto]">
        <div>
          <p>
            <bdi dir="ltr" className="text-4xl leading-none font-semibold tabular-nums">
              ${EXAMPLE.usd}
            </bdi>{' '}
            <span className="text-muted-foreground">{t('a month, paid to AWS')}</span>
          </p>
          <button type="button" onClick={press} className={button}>
            {now ? t('Start again') : t('Approve this plan')}
          </button>
        </div>
        <ol className="text-[0.9375rem]">
          {EXAMPLE.steps.map((step, i) => {
            const done = i < 2 || now > i - 1
            const busy = !done && now === i - 1
            return (
              <li
                key={step.name}
                className={classes('flex items-center gap-3 py-1', done || busy ? 'text-foreground' : 'text-muted-foreground')}
              >
                <span
                  aria-hidden
                  className={classes(
                    'grid size-5 shrink-0 place-items-center rounded-full border transition-colors',
                    done
                      ? 'border-accent-strong bg-accent-strong text-background'
                      : busy
                        ? 'border-info text-info'
                        : 'border-border-strong'
                  )}
                >
                  {done ? (
                    <Check className="size-3.5 stroke-3" />
                  ) : busy ? (
                    <LoaderCircle className="size-3.5 animate-spin" />
                  ) : null}
                </span>
                <span className="flex-1">{t(step.name)}</span>
                <bdi dir="ltr" className="tabular-nums">
                  {minutes(step.seconds)}
                </bdi>
              </li>
            )
          })}
        </ol>
        <p className="text-center">
          <span dir="ltr" className="block min-w-36 text-5xl leading-none font-semibold tabular-nums">
            <Rolling value={Math.floor(clock / 60)} trend={1} />
            <Rolling value={clock % 60} prefix=":" format={{ minimumIntegerDigits: 2 }} trend={1} />
          </span>
          <span className="text-sm text-muted-foreground">{t('minutes')}</span>
        </p>
      </div>
    </div>
  )
}

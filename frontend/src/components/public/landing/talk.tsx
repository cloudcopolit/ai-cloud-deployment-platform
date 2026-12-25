'use client'

import { RotateCcw } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'

import { classes } from '@/lib/classes'
import { useSeen } from '@/lib/use-seen'
import { useStill } from '@/lib/use-still'
import { useText } from '#text'
import { SMALL_BUTTON } from './route-panels'

/** An example of a conversation over MCP. It is there from the start; when it comes into view it is
 *  said once more, line by line. */
export function Talk() {
  const t = useText()
  const box = useRef<HTMLDivElement>(null)
  const seen = useSeen(box, '0px 0px -25% 0px')
  const still = useStill()
  const [thinks, setThinks] = useState(false)
  const [round, setRound] = useState(0)

  useEffect(() => {
    if (!seen || still) return
    const start = setTimeout(() => setThinks(true), 0)
    const end = setTimeout(() => setThinks(false), 1900)
    return () => {
      clearTimeout(start)
      clearTimeout(end)
    }
  }, [seen, still, round])

  return (
    <div ref={box} className="grid gap-3">
      <p className="max-w-md justify-self-end rounded-xl rounded-ee-xs bg-primary px-4 py-3 text-primary-foreground">
        {t('Why is staging slow? Fix it if you can.')}
      </p>
      <div className="relative max-w-md justify-self-start rounded-xl rounded-es-xs border bg-background p-4">
        <div className={classes('transition-opacity duration-300', thinks && 'opacity-0')}>
          <p>{t('Memory has been above 90% since noon. I prepared a plan that doubles it.')}</p>
          <p className="mt-3.5 border-t pt-3.5 text-muted-foreground">
            {t('Nothing has changed yet.')}{' '}
            <a href="#how-it-works" className="text-info underline underline-offset-4">
              {t('Read and approve the plan')}
            </a>
          </p>
        </div>
        {thinks ? (
          <span aria-hidden className="absolute start-4 top-6 flex gap-1.5">
            {[0, 1, 2].map((i) => (
              <span
                key={i}
                className="size-2 animate-bounce rounded-full bg-muted-foreground"
                style={{ animationDelay: `${i * 130}ms` }}
              />
            ))}
          </span>
        ) : null}
      </div>
      <p className="flex items-center gap-2 text-sm text-muted-foreground">
        {t('Example conversation')}
        {still ? null : (
          <button type="button" onClick={() => setRound((n) => n + 1)} className={SMALL_BUTTON}>
            <RotateCcw aria-hidden className="size-3.5" />
            {t('Replay')}
          </button>
        )}
      </p>
    </div>
  )
}

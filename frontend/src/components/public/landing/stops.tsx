'use client'

import { useEffect, useRef, useState, type ComponentType } from 'react'

import type { Plain } from '@/lib/text/say'
import { classes } from '@/lib/classes'
import { useText } from '#text'
import { CodeToKeep, OnePlan, Repair, WayBack } from './route-panels'

const STOPS: { title: Plain; text: Plain; panel: ComponentType }[] = [
  {
    title: 'It finds what would break, and fixes it',
    text: 'Each finding names the file and the line. Where a rule fits, you get the change as a patch to review.',
    panel: Repair
  },
  {
    title: 'It writes infrastructure you can keep',
    text: 'Readable OpenTofu, written by rules and not by a language model. Download it and take it with you when you leave.',
    panel: CodeToKeep
  },
  {
    title: 'You approve exactly one plan',
    text: 'The AI proposes and rules check. If anything in the plan changes after you approved it, your approval no longer counts.',
    panel: OnePlan
  },
  {
    title: 'It runs, and there is a way back',
    text: 'A new release starts beside the old one and takes over when it answers. The release before is one step away.',
    panel: WayBack
  }
]

/** Four stops. On a wide screen the picture beside them stays and changes; on a phone, and without
 *  script, each picture stands under its text. */
export function Stops() {
  const t = useText()
  const list = useRef<HTMLOListElement>(null)
  const [at, setAt] = useState(0)
  useEffect(() => {
    // the last stop that reached the middle of the screen is the one that is read, also after a jump
    const reached = new Set<number>()
    const sight = new IntersectionObserver(
      (entries) => {
        for (const { target, isIntersecting } of entries) {
          const stop = Number((target as HTMLElement).dataset.stop)
          if (isIntersecting) reached.add(stop)
          else reached.delete(stop)
        }
        setAt(Math.max(0, ...reached))
      },
      { rootMargin: '9999px 0px -50% 0px' }
    )
    list.current?.querySelectorAll('[data-stop]').forEach((stop) => sight.observe(stop))
    return () => sight.disconnect()
  }, [])
  const Panel = STOPS[at].panel
  return (
    <>
      <ol ref={list}>
        {STOPS.map(({ title, text, panel: Own }, i) => (
          <li key={title} data-stop={i} className="flex flex-col justify-center py-10 lg:min-h-96 lg:py-0">
            <h3
              className={classes(
                'text-2xl font-semibold transition-colors duration-300 sm:text-3xl',
                i !== at && 'lg:text-muted-foreground'
              )}
            >
              {t(title)}
            </h3>
            <p className="mt-3 max-w-md text-muted-foreground">{t(text)}</p>
            <div data-inline className="mt-6 lg:hidden">
              <Own />
            </div>
          </li>
        ))}
      </ol>
      <div data-pinned className="sticky top-[max(7rem,calc(50vh-10rem))] mt-10 hidden h-80 items-center self-start lg:grid">
        <div key={at} className="panel-turns-up">
          <Panel />
        </div>
      </div>
    </>
  )
}

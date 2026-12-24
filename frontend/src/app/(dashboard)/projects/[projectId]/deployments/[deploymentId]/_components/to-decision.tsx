'use client'

import { ArrowDown, ArrowUp } from 'lucide-react'
import { useEffect, useState } from 'react'

import { cn } from '@/lib/utils'
import { useText } from '#text'

/** The bar at the bottom that leads to the decision, where it does not stand beside the plan. While the
 *  decision is on the screen the bar is gone: it would lie over what somebody decides with. */
export function ToDecision({ children }: { children: React.ReactNode }) {
  const t = useText()
  const [place, setPlace] = useState<'above' | 'here' | 'below'>('below')
  useEffect(() => {
    const decision = document.getElementById('decision')
    if (!decision) return
    const sight = new IntersectionObserver(
      ([{ isIntersecting, boundingClientRect }]) =>
        setPlace(isIntersecting ? 'here' : boundingClientRect.top < 0 ? 'above' : 'below'),
      // what lies under the bar at the top is not to be seen
      { rootMargin: '-64px 0px 0px 0px' }
    )
    sight.observe(decision)
    return () => sight.disconnect()
  }, [])
  const Arrow = place === 'above' ? ArrowUp : ArrowDown
  return (
    <a
      href="#decision"
      className={cn(
        'sticky bottom-0 z-20 -mx-4 flex min-h-12 items-center justify-between gap-3 border-t border-border-strong bg-popover px-4 text-sm font-medium sm:-mx-6 sm:px-6 wide:hidden print:hidden',
        place === 'here' && 'invisible'
      )}
    >
      <span>{children}</span>
      <span className="inline-flex items-center gap-1 whitespace-nowrap text-info">
        {t('To the decision')} <Arrow className="size-4" aria-hidden />
      </span>
    </a>
  )
}

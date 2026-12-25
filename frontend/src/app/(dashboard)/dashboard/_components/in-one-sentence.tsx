'use client'

import { useOverview } from '@/components/deployments/live-overview'
import type { Overview } from '@/lib/api/schemas'
import type { Say } from '@/lib/text/say'
import { useText } from '#text'

/** The page in a line, before anybody reads a table. */
function sentence({ waiting, attention, environments }: Overview, t: Say): string {
  const yours = waiting.filter((plan) => plan.your_decision === 'allowed').length
  const places = new Set(attention.map((item) => item.environment.id)).size
  const parts = [
    yours === 1
      ? t('One plan waits for your decision.')
      : yours
        ? t('{count} plans wait for your decision.', { count: yours })
        : '',
    places === 1 ? t('One environment needs a look.') : places ? t('{count} environments need a look.', { count: places }) : ''
  ].filter(Boolean)
  if (parts.length) return parts.join(' ')
  if (!environments.length) return t('Nothing runs yet.')
  const watched = environments.filter((row) => row.health.state === 'healthy').length
  const quiet = t('Nothing waits for you.')
  if (!watched) return quiet
  return `${quiet} ${watched === 1 ? t('One environment answers from outside.') : t('{count} environments answer from outside.', { count: watched })}`
}

export function InOneSentence({ initial }: { initial: Overview }) {
  const t = useText()
  return sentence(useOverview(initial).overview, t)
}

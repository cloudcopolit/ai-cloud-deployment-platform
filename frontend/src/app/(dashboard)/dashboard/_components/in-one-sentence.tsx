'use client'

import { useOverview } from '@/components/deployments/live-overview'
import type { Overview } from '@/lib/api/schemas'

const count = (n: number, one: string, many: string) => `${n === 1 ? 'One' : n} ${n === 1 ? one : many}`

/** The page in one sentence, before anybody reads a table. */
function sentence({ waiting, attention, environments }: Overview): string {
  const yours = waiting.filter((plan) => plan.your_decision === 'allowed').length
  const places = new Set(attention.map((item) => item.environment.id)).size
  const parts = [
    yours && `${count(yours, 'plan waits', 'plans wait')} for your decision`,
    places &&
      `${yours ? count(places, 'environment needs', 'environments need').toLowerCase() : count(places, 'environment needs', 'environments need')} a look`
  ].filter(Boolean)
  if (parts.length) return `${parts.join(' and ')}.`
  const watched = environments.filter((row) => row.health.state === 'healthy').length
  if (!environments.length) return 'Nothing runs yet.'
  return watched
    ? `Nothing waits for you. ${count(watched, 'environment answers', 'environments answer')} from outside.`
    : 'Nothing waits for you.'
}

export function InOneSentence({ initial }: { initial: Overview }) {
  return sentence(useOverview(initial).overview)
}

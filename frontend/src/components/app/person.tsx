import { Cloud, KeyRound, Workflow } from 'lucide-react'

import type { Actor } from '@/lib/api/schemas'
import { ENGLISH, type Say } from '@/lib/text/say'
import { cn } from '@/lib/utils'
import { useText } from '#text'

function initials(name: string): string {
  return name
    .split(/\s+/)
    .map((part) => part[0] ?? '')
    .join('')
    .slice(0, 2)
    .toUpperCase()
}

/** A token acts for a person, and CloudPilot acts by a rule that a person set. */
export function actorText(actor: Actor, t: Say = ENGLISH): string {
  const name = actor.name ?? t('somebody whose account is closed')
  if (actor.kind === 'cloudpilot') return 'CloudPilot'
  if (actor.kind === 'token') {
    const token = actor.token ?? ''
    return actor.you ? t('Your API token {token}', { token }) : t('API token {token} of {name}', { token, name })
  }
  if (actor.kind === 'rule') return actor.you ? t('CloudPilot, by your rule') : t('CloudPilot, by a rule of {name}', { name })
  if (actor.name === null) return t('Somebody whose account is closed')
  return actor.you ? t('{name} (you)', { name }) : name
}

const SIGN = { token: KeyRound, rule: Workflow, cloudpilot: Cloud }

export function Person({ actor, className }: { actor: Actor | null; className?: string }) {
  const t = useText()
  if (!actor) return <span className={cn('text-muted-foreground', className)}>{t('Not recorded')}</span>
  const Sign = actor.kind === 'person' ? null : SIGN[actor.kind]
  return (
    <span className={cn('inline-flex min-w-0 items-start gap-1.5', className)}>
      <span
        aria-hidden
        className={cn(
          'grid size-5 shrink-0 place-items-center border text-[0.625rem] leading-none font-semibold',
          Sign ? 'rounded-sm bg-background text-muted-foreground' : 'rounded-full bg-secondary'
        )}
      >
        {Sign ? <Sign className="size-3" /> : initials(actor.name ?? '?')}
      </span>
      <span className="min-w-0 break-words">{actorText(actor, t)}</span>
    </span>
  )
}

import { Cloud, KeyRound, Workflow } from 'lucide-react'

import type { Actor } from '@/lib/api/schemas'
import { cn } from '@/lib/utils'

function initials(name: string): string {
  return name
    .split(/\s+/)
    .map((part) => part[0] ?? '')
    .join('')
    .slice(0, 2)
    .toUpperCase()
}

/** A token acts for a person, and CloudPilot acts by a rule that a person set. */
export function actorText(actor: Actor): string {
  const name = actor.name ?? 'somebody whose account is closed'
  if (actor.kind === 'cloudpilot') return 'CloudPilot'
  if (actor.kind === 'token') return actor.you ? `Your API token ${actor.token}` : `API token ${actor.token} of ${name}`
  if (actor.kind === 'rule') return actor.you ? 'CloudPilot, by your rule' : `CloudPilot, by a rule of ${name}`
  if (actor.name === null) return 'Somebody whose account is closed'
  return actor.you ? `${name} (you)` : name
}

const SIGN = { token: KeyRound, rule: Workflow, cloudpilot: Cloud }

export function Person({ actor, className }: { actor: Actor | null; className?: string }) {
  if (!actor) return <span className={cn('text-muted-foreground', className)}>Not recorded</span>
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
      <span className="min-w-0 break-words">{actorText(actor)}</span>
    </span>
  )
}

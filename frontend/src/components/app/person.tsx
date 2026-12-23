import { KeyRound, Workflow } from 'lucide-react'

import { cn } from '@/lib/utils'

/** Who did something. A token acts for a person, and CloudPilot acts by a rule a person set. */
export type Actor =
  | { kind: 'person'; name: string; you?: boolean }
  | { kind: 'token'; name: string; of: string }
  | { kind: 'rule'; name: string }

function initials(name: string): string {
  return name
    .split(/\s+/)
    .map((part) => part[0] ?? '')
    .join('')
    .slice(0, 2)
    .toUpperCase()
}

export function actorText(actor: Actor): string {
  if (actor.kind === 'token') return `API token ${actor.name} of ${actor.of}`
  if (actor.kind === 'rule') return `CloudPilot, by the rule “${actor.name}”`
  return actor.you ? `${actor.name} (you)` : actor.name
}

export function Person({ actor, className }: { actor: Actor | null; className?: string }) {
  if (!actor) return <span className={cn('text-muted-foreground', className)}>Not recorded</span>
  return (
    <span className={cn('inline-flex min-w-0 items-start gap-1.5', className)}>
      <span
        aria-hidden
        className={cn(
          'grid size-5 shrink-0 place-items-center border text-[0.625rem] leading-none font-semibold',
          actor.kind === 'person' ? 'rounded-full bg-secondary' : 'rounded-sm bg-background text-muted-foreground'
        )}
      >
        {actor.kind === 'person' ? initials(actor.name) : actor.kind === 'token' ? <KeyRound className="size-3" /> : <Workflow className="size-3" />}
      </span>
      <span className="min-w-0 break-words">{actorText(actor)}</span>
    </span>
  )
}

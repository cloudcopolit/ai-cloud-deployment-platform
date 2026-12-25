import { classes } from '@/lib/classes'
import type { Link } from './shape'

/** One link of a drawing, the same in the still picture and in the one that moves. */
export function Line({ link, d, state }: { link: Link; d: string; state?: 'lit' | 'dimmed' | 'faint' }) {
  if (link.hidden) return null
  const waits = link.alive === false
  return (
    <path
      d={d}
      fill="none"
      pathLength={link.fresh ? 1 : undefined}
      strokeWidth={state === 'lit' ? 2.25 : 1.5}
      strokeDasharray={link.fresh ? undefined : waits || link.kind === 'needs' ? '5 6' : undefined}
      className={classes(
        'transition-[stroke,opacity] duration-200',
        link.alive ? 'stroke-accent-strong' : link.kind === 'request' && !waits ? 'stroke-info' : 'stroke-border-strong',
        waits && 'opacity-60',
        state === 'dimmed' && 'opacity-10',
        state === 'faint' && 'opacity-30',
        link.fresh && 'link-draw'
      )}
    />
  )
}

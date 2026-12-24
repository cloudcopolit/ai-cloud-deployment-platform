import type { LookProps } from '@/components/board/still'
import { classes } from '@/lib/classes'
import type { PartData } from './shape'
import { Tile } from './tile'

/** One part of a design on the board. */
export function PartLook({ part: { data }, dimmed, chosen }: LookProps<PartData>) {
  const { component, icon, name, under, hidden, fresh } = data
  return (
    <div
      className={classes(
        'flex size-full items-center gap-2.5 rounded-lg px-2.5 text-start transition-[opacity,transform,border-color] duration-200',
        component ? 'border bg-card' : 'border border-dashed',
        component && 'cursor-pointer hover:border-border-strong',
        chosen && 'border-info outline-1 outline-info',
        fresh && 'node-glow',
        hidden ? 'translate-y-1 scale-90 opacity-0' : dimmed && 'opacity-40'
      )}
    >
      <Tile src={icon} />
      <span className="min-w-0">
        <span className="block truncate text-sm leading-tight font-medium">{name}</span>
        <span className="block truncate text-xs text-muted-foreground">{under}</span>
      </span>
    </div>
  )
}

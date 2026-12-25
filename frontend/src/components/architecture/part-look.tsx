import type { LookProps } from '@/components/board/still'
import { classes } from '@/lib/classes'
import { LANGUAGES } from '@/lib/text/language'
import { useText } from '#text'
import type { PartData } from './shape'
import { Tile } from './tile'

/** One part of a design on the board. */
export function PartLook({ part: { data }, dimmed, chosen }: LookProps<PartData>) {
  const { component, icon, name, under, hidden, fresh } = data
  const { language } = useText()
  return (
    <div
      dir={LANGUAGES[language].direction}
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
        {/* a Latin name in an Arabic tile loses its end, not its beginning */}
        <span
          dir="auto"
          className={classes('block truncate text-sm leading-tight font-medium', language === 'ar' && 'text-right')}
        >
          {name}
        </span>
        <span className="block truncate text-xs text-muted-foreground">{under}</span>
      </span>
    </div>
  )
}

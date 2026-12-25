import { SpriteIcon } from '@/components/brand/icons'
import { classes } from '@/lib/classes'

/** An official AWS icon, unmodified, on its light tile in both themes (icon terms). */
export function Tile({ src, className }: { src: string | null; className?: string }) {
  return (
    <span className={classes('grid size-8 shrink-0 place-items-center rounded-md border bg-icon-surface', className)}>
      {src ? (
        // eslint-disable-next-line @next/next/no-img-element
        <img src={src} alt="" className="size-[72%]" />
      ) : (
        <SpriteIcon name="ui-box" className="size-4 text-muted-foreground" />
      )}
    </span>
  )
}

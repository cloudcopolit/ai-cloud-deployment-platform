import { classes } from '@/lib/classes'
import type { Frame as FrameShape } from './shape'

/** A border around parts that belong together: an account, a private network. */
export function Frame({ frame }: { frame: FrameShape }) {
  return (
    <div
      className={classes(
        'rounded-xl border bg-foreground/2 transition-opacity duration-200',
        frame.faint && 'border-dashed opacity-40',
        frame.tone === 'network' ? 'border-[#8c4fff]/60' : 'border-border-strong/60'
      )}
      style={{ width: frame.width, height: frame.height }}
    >
      <span dir="auto" className="flex items-center gap-2 p-2.5 text-xs font-medium text-muted-foreground">
        {/* eslint-disable-next-line @next/next/no-img-element -- a small file of ours, or an official icon as it came */}
        {frame.icon ? <img src={frame.icon} alt="" className="size-5 object-contain" /> : null}
        {frame.title}
        {frame.subtitle ? (
          <span className="font-mono font-normal" dir="ltr">
            {frame.subtitle}
          </span>
        ) : null}
      </span>
    </div>
  )
}

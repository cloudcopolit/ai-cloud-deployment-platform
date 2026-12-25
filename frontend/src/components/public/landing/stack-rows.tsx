import { classes } from '@/lib/classes'
import { useText } from '#text'
import { nameOf, STACK, StackLogo, type LogoName } from './logos'

/** A row without an end (`row` in components/motion/follow.ts). Without motion it is a list that wraps. */
function Row({ names, speed, label }: { names: LogoName[]; speed: number; label: string }) {
  const list = (again: boolean) => (
    <ul
      aria-label={again ? undefined : label}
      aria-hidden={again || undefined}
      className={classes(
        'flex shrink-0 gap-3 pe-3 motion-reduce:shrink motion-reduce:flex-wrap motion-reduce:justify-center motion-reduce:px-4',
        again && 'motion-reduce:hidden'
      )}
    >
      {names.map((name) => (
        <li
          key={name}
          className="flex h-[4.5rem] shrink-0 items-center gap-3.5 rounded-lg border bg-card px-5 font-medium transition-[border-color,background-color] hover:border-border-strong hover:bg-accent"
        >
          <StackLogo name={name} className="size-8" />
          {nameOf(name)}
        </li>
      ))}
    </ul>
  )
  return (
    <div
      data-motion="row"
      data-speed={speed}
      dir="ltr"
      role="group"
      aria-label={label}
      tabIndex={0}
      className="overflow-hidden py-2.5 -outline-offset-3 motion-safe:mask-[linear-gradient(90deg,transparent,#000_9%,#000_91%,transparent)]"
    >
      <div className="flex w-max motion-reduce:w-auto">
        {list(false)}
        {list(true)}
      </div>
    </div>
  )
}

const HALF = Math.ceil(STACK.length / 2)

export function StackRows() {
  const t = useText()
  return (
    <>
      <Row names={STACK.slice(0, HALF)} speed={0.9} label={t('Works with')} />
      <Row names={STACK.slice(HALF)} speed={-0.9} label={t('Works with')} />
    </>
  )
}

import Link from 'next/link'

import { classes } from '@/lib/classes'

/*
 * What moves on the public pages (project_context/34-frontend-design.md, "Motion"). These parts only
 * mark themselves with `data-motion`. They are complete without any script; `Moves` fetches what
 * moves them after the page is there.
 */

/** Comes a little up when it is scrolled into view. */
export function Rise({ children, after = 0, className }: { children: React.ReactNode; after?: number; className?: string }) {
  return (
    <div data-motion="rise" data-after={after} className={className}>
      {children}
    </div>
  )
}

/**
 * A heading whose words stand up one after the other. The first heading of a page does it at once, in
 * CSS (`word-stands-up`). Search engines and screen readers get the sentence as it is.
 */
export function Title({
  children,
  id,
  as: Heading = 'h2',
  className
}: {
  children: string
  id?: string
  as?: 'h1' | 'h2'
  className?: string
}) {
  const first = Heading === 'h1'
  return (
    <Heading
      id={id}
      data-motion={first ? undefined : 'title'}
      className={classes('font-brand font-semibold text-balance', className)}
    >
      {children.split(' ').map((word, i) => (
        <span key={`${word}${i}`}>
          <span className="inline-block perspective-[600px]">
            <span
              data-word
              className={classes('inline-block', first && 'word-stands-up')}
              style={first ? { animationDelay: `${i * 45}ms` } : undefined}
            >
              {word}
            </span>
          </span>{' '}
        </span>
      ))}
    </Heading>
  )
}

/** A block that leans under the pointer. Nothing leans where somebody decides. */
export function Tilt({ children, className }: { children: React.ReactNode; className?: string }) {
  return (
    <div
      data-motion="tilt"
      className={classes(
        'group/tilt relative rounded-xl border bg-card transition-[border-color] hover:border-border-strong',
        className
      )}
    >
      {children}
      <span
        aria-hidden
        className="pointer-events-none absolute inset-0 rounded-[inherit] bg-[radial-gradient(360px_circle_at_var(--light-x,50%)_var(--light-y,50%),color-mix(in_oklab,var(--info)_20%,transparent),transparent_70%)] opacity-0 transition-opacity group-hover/tilt:opacity-100"
      />
    </div>
  )
}

/** A link that comes a little towards the pointer. */
export function Magnet({ href, className, children }: { href: string; className?: string; children: React.ReactNode }) {
  return (
    <span data-motion="magnet" className="inline-flex max-w-full">
      <Link href={href} className={className}>
        {children}
      </Link>
    </span>
  )
}

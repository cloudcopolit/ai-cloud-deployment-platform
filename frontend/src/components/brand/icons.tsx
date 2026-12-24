import { cn } from '@/lib/utils'

type SpritePrefix = 'ui' | 'cloud' | 'aws' | 'k8s' | 'docker'
export type IconName = `${SpritePrefix}-${string}`

/**
 * An icon from the CloudPilot sprite (public/icons/sprite.svg). It inherits the text color and
 * is decorative: put the meaning in nearby text. The stroke style sits on the sprite's root
 * <svg>, which a <use> of another file does not inherit, so it is repeated here.
 */
export function SpriteIcon({ name, className }: { name: IconName; className?: string }) {
  return (
    <svg
      aria-hidden
      focusable="false"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={1.75}
      strokeLinecap="round"
      strokeLinejoin="round"
      className={cn('size-5 shrink-0', className)}
    >
      <use href={`/icons/sprite.svg#${name}`} />
    </svg>
  )
}

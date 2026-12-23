import { Time as Moment } from '@/components/app/time'

/** The same clock as in the customers' application; `none` says what an empty moment means. */
export function Time({ at, none = 'Never' }: { at: string | null; none?: string }) {
  return at ? <Moment at={at} /> : <span className="text-muted-foreground">{none}</span>
}

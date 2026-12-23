import { Time as Moment } from '@/components/app/time'

/** The same clock as in the customers' application; `none` says what an empty moment means. */
export function Time({ at, none = 'Never', show }: { at: string | null; none?: string; show?: 'exact' }) {
  return at ? <Moment at={at} show={show} /> : <span className="text-muted-foreground">{none}</span>
}

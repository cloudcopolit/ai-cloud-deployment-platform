import { formatRelative } from '@/lib/format'

/** "3 minutes ago", with the exact time for whoever needs it. */
export function Time({ at, none = 'Never' }: { at: string | null; none?: string }) {
  if (!at) return <span className="text-muted-foreground">{none}</span>
  return (
    <time dateTime={at} title={new Date(at).toISOString().replace('T', ' ').slice(0, 19) + ' UTC'} className="whitespace-nowrap">
      {formatRelative(at)}
    </time>
  )
}

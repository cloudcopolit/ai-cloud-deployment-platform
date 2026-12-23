import { formatUsd } from '@/lib/format'
import { cn } from '@/lib/utils'

/** Whole amounts line up in a column: the typeface's digits have one width. */
export function Money({ usd, per, className }: { usd: number | null; per?: 'month'; className?: string }) {
  if (usd === null) return <span className={cn('text-muted-foreground', className)}>—</span>
  return (
    <bdi className={cn('whitespace-nowrap tabular-nums', className)}>
      {formatUsd(usd)}
      {per ? <span className="text-muted-foreground"> a month</span> : null}
    </bdi>
  )
}

/** A difference, always with its sign. No color: dearer is not wrong, and cheaper is not right. */
export function MoneyChange({ usd, className }: { usd: number; className?: string }) {
  if (Math.abs(usd) < 0.005) return <span className={cn('text-muted-foreground', className)}>no change</span>
  return (
    <bdi dir="ltr" className={cn('whitespace-nowrap tabular-nums', className)}>
      <span aria-hidden>{usd > 0 ? '+' : '−'}</span>
      <span className="sr-only">{usd > 0 ? 'adds ' : 'saves '}</span>
      {formatUsd(Math.abs(usd))}
    </bdi>
  )
}

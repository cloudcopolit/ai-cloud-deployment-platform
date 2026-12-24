import { ArrowRight } from 'lucide-react'

import { Money } from '@/components/app/money'
import type { Suggestion } from '@/lib/api/schemas'
import { shortSha } from '@/lib/format'
import { cn } from '@/lib/utils'
import { useText } from '#text'

function Row({ name, last, children }: { name: string; last?: boolean; children: React.ReactNode }) {
  return (
    <div className={cn('flex flex-wrap justify-between gap-x-4', last && 'border-t pt-1.5')}>
      <dt className="text-muted-foreground">{name}</dt>
      <dd className="inline-flex items-center gap-1.5 tabular-nums">{children}</dd>
    </div>
  )
}

function Becomes() {
  return <ArrowRight className="size-3.5 text-muted-foreground rtl:rotate-180" aria-label={useText()('becomes')} />
}

/** What a suggestion would change: each setting, the commit and the price, before and after. */
export function SettingChanges({
  changes,
  commit,
  before,
  after
}: {
  changes: Suggestion['changes']
  commit?: string | null
  before?: number | null
  after?: number | null
}) {
  const t = useText()
  const priced = typeof before === 'number' && typeof after === 'number'
  if (!changes.length && !commit && !priced) return null
  return (
    <dl className="space-y-1.5 text-sm">
      {changes.map((change) => (
        <Row key={`${change.service}-${change.setting}`} name={change.setting + (change.service ? ` (${change.service})` : '')}>
          {change.before}
          <Becomes />
          <span className="font-medium">{change.after}</span>
        </Row>
      ))}
      {commit ? (
        <Row name={t('Commit')}>
          <span className="font-mono">{shortSha(commit)}</span>
        </Row>
      ) : null}
      {priced ? (
        <Row name={t('Price a month')} last={changes.length > 0 || Boolean(commit)}>
          <Money usd={before} />
          <Becomes />
          <Money usd={after} className="font-medium" />
        </Row>
      ) : null}
    </dl>
  )
}

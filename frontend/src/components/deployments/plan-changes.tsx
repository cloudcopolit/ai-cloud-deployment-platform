import Image from 'next/image'

import { Disclosure } from '@/components/app/disclosure'
import { AWS_ICONS } from '@/lib/aws-icons/manifest'
import { useText } from '#text'
import type { Action, Change, Changes, Counts, Impact } from '@/lib/deployments/changes'
import type { Plain } from '@/lib/text/say'
import { cn } from '@/lib/utils'

/* The signs of the planning tools engineers know, always next to the word. */
export const ACTION: Record<Action, { sign: string; word: Plain; className: string }> = {
  delete: { sign: '−', word: 'Removed', className: 'text-destructive' },
  replace: { sign: '±', word: 'Replaced', className: 'text-warning' },
  update: { sign: '~', word: 'Changed', className: 'text-foreground' },
  create: { sign: '+', word: 'New', className: 'text-muted-foreground' }
}

const IMPACT: Record<Exclude<Impact, 'routine'>, { label: Plain; className: string }> = {
  data: { label: 'Deletes data', className: 'border-destructive bg-destructive/10 text-destructive' },
  outage: { label: 'Interrupts', className: 'border-warning/70 text-warning' },
  access: { label: 'Changes access', className: 'border-border-strong text-foreground' }
}

function Sign({ action, className }: { action: Action; className?: string }) {
  const t = useText()
  const { sign, word, className: tone } = ACTION[action]
  return (
    <span className={cn('inline-flex items-baseline gap-2 text-sm font-medium', tone, className)}>
      <span aria-hidden className="w-3 text-center font-mono text-base leading-none font-semibold">
        {sign}
      </span>
      {t(word)}
    </span>
  )
}

function What({ change }: { change: Change }) {
  const t = useText()
  return (
    <span className="flex min-w-0 items-start gap-2.5">
      {change.icon ? (
        <span className="mt-0.5 shrink-0 rounded-sm bg-icon-surface p-px">
          <Image src={AWS_ICONS[change.icon].src} alt="" width={20} height={20} unoptimized />
        </span>
      ) : null}
      <span className="min-w-0">
        <span className="block text-sm font-medium">
          {t.known(change.title)}
          {change.name ? ' ' : null}
          {change.name ? <bdi className="font-normal text-muted-foreground">{change.name}</bdi> : null}
        </span>
        {change.address !== change.title ? (
          <span dir="ltr" className="block font-mono text-xs break-all text-muted-foreground">
            {change.address}
          </span>
        ) : null}
      </span>
    </span>
  )
}

/** Each loss gets its own paragraph: what, what it does to people, and why. */
export function DangerousChanges({ changes }: { changes: Change[] }) {
  const t = useText()
  return (
    <ul className="divide-y overflow-hidden rounded-xl border">
      {changes.map((change) => {
        const impact = change.loss && change.loss.impact !== 'routine' ? IMPACT[change.loss.impact] : null
        return (
          <li
            key={change.address}
            className={cn(
              'grid gap-x-4 gap-y-2 border-s-4 p-4 sm:grid-cols-[6.5rem_minmax(0,1fr)_auto]',
              change.loss?.impact === 'data' ? 'border-s-destructive' : 'border-s-warning'
            )}
          >
            <Sign action={change.action} />
            <div className="min-w-0 space-y-2">
              <What change={change} />
              <p className="max-w-prose text-base">{change.loss ? t.known(change.loss.text) : null}</p>
              {change.because.length ? (
                <p className="text-sm text-muted-foreground">
                  {t.rich('Because this setting changes: {settings}', {
                    settings: <code className="font-mono text-foreground">{change.because.join(', ')}</code>
                  })}
                </p>
              ) : null}
            </div>
            {impact ? (
              <span
                className={cn(
                  'h-fit w-fit rounded-sm border px-1.5 py-0.5 text-xs font-semibold whitespace-nowrap max-sm:row-start-1',
                  impact.className
                )}
              >
                {t(impact.label)}
              </span>
            ) : null}
          </li>
        )
      })}
    </ul>
  )
}

export function ChangeList({ changes, label }: { changes: Change[]; label: string }) {
  return (
    <ul aria-label={label} className="divide-y overflow-hidden rounded-xl border">
      {changes.map((change) => (
        <li key={change.address} className="grid gap-x-4 gap-y-1 px-4 py-2.5 sm:grid-cols-[6.5rem_minmax(0,1fr)]">
          <Sign action={change.action} />
          <What change={change} />
        </li>
      ))}
    </ul>
  )
}

export function RoutineChanges({ changes }: { changes: Changes['routine'] }) {
  const t = useText()
  if (!changes.length) return null
  return (
    <Disclosure title={t('Replaced with every release')} count={t.list([String(changes.length), t('nothing to decide')])}>
      <ChangeList changes={changes} label={t('Replaced with every release')} />
    </Disclosure>
  )
}

/** The numbers of the plan, danger first. Zero is written too: "0 removed" is an information. */
export function ChangeCounts({ counts, className }: { counts: Counts; className?: string }) {
  const t = useText()
  const rows: [Action, number][] = [
    ['delete', counts.removed],
    ['replace', counts.replaced],
    ['update', counts.changed],
    ['create', counts.added]
  ]
  return (
    <ul className={cn('grid grid-cols-4 divide-x rounded-lg border text-center', className)}>
      {rows.map(([action, count]) => (
        <li key={action} className="px-1 py-2">
          <span
            className={cn(
              'block text-lg leading-tight font-semibold tabular-nums',
              count ? ACTION[action].className : 'text-muted-foreground'
            )}
          >
            {count}
          </span>
          <span className="block text-xs text-muted-foreground">{t(ACTION[action].word)}</span>
        </li>
      ))}
    </ul>
  )
}

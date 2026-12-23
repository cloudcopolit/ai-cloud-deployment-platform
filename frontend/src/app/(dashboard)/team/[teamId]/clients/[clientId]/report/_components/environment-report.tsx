import { Time } from '@/components/app/time'
import type { Actor, Health, ReportEnvironment } from '@/lib/api/schemas'
import { formatUsd, shortSha } from '@/lib/format'
import type { Plain, Say } from '@/lib/text/say'
import { minutes } from './numbers'

const STATE: Record<Health['state'], Plain> = {
  healthy: 'Healthy',
  failing: 'Does not answer',
  unwatched: 'Not watched',
  nothing_runs: 'Nothing runs',
  asleep: 'Sleeps'
}

function Fact({ name, children }: { name: string; children: React.ReactNode }) {
  return (
    <div>
      <dt className="text-xs text-muted-foreground">{name}</dt>
      <dd className="mt-0.5 text-sm">{children}</dd>
    </div>
  )
}

function reachable(e: ReportEnvironment, t: Say): string {
  if (!e.watched) return t('Not watched')
  const duration = minutes(e.minutes_down, t)
  const away = !e.outages
    ? ''
    : e.outages === 1
      ? t('Not reachable once, {duration}', { duration })
      : t('Not reachable {count} times, {duration} together', { count: e.outages, duration })
  const share = e.answered_percent === null ? '' : t('Reachable for {percent} of the time', { percent: `${e.answered_percent}%` })
  return [share, away || (share ? '' : t('Not at any time'))].filter(Boolean).join('. ')
}

function approvedBy(by: Actor | null, t: Say): React.ReactNode {
  if (by?.kind === 'rule') return t('A rule agreed in advance')
  return by?.name ? <bdi>{by.name}</bdi> : t('Nobody by name')
}

export function EnvironmentReport({ environment: e, t }: { environment: ReportEnvironment; t: Say }) {
  return (
    <section aria-labelledby={e.id} className="space-y-3 rounded-xl border bg-card p-4 sm:p-5 print:break-inside-avoid">
      <h3 id={e.id} className="flex flex-wrap items-baseline gap-x-3 font-semibold">
        <bdi>{e.name}</bdi>
        {e.url ? (
          <a
            href={e.url}
            dir="ltr"
            className="inline-flex min-h-6 items-center text-sm font-normal break-all text-muted-foreground underline underline-offset-4"
          >
            {e.url.replace(/^https?:\/\//, '')}
          </a>
        ) : null}
      </h3>
      {e.hidden ? (
        <p className="text-sm text-muted-foreground">{t('You may not see more of this environment.')}</p>
      ) : (
        <>
          <dl className="grid gap-x-6 gap-y-3 sm:grid-cols-2 lg:grid-cols-4">
            {e.health ? <Fact name={t('Now')}>{t(STATE[e.health.state])}</Fact> : null}
            <Fact name={t('Reachable')}>{reachable(e, t)}</Fact>
            {e.place ? (
              <Fact name={t('Runs on')}>
                <bdi>{e.place.kind === 'aws' ? `AWS ${e.place.name}` : e.place.name}</bdi>
              </Fact>
            ) : null}
            {e.aws_usd === null ? null : (
              <Fact name={t('Costs at AWS')}>
                <bdi className="tabular-nums">{formatUsd(e.aws_usd)}</bdi>
                <span className="block text-xs text-muted-foreground">
                  {t(e.aws_counted ? 'AWS counted this' : 'Estimated from the plans, in part or in whole')}
                </span>
              </Fact>
            )}
          </dl>
          <Releases environment={e} t={t} />
        </>
      )}
    </section>
  )
}

function Releases({ environment: e, t }: { environment: ReportEnvironment; t: Say }) {
  return (
    <div className="space-y-2 border-t pt-3 text-sm">
      {e.releases.length ? (
        <table className="w-full">
          <caption className="sr-only">{t('New versions of {environment}', { environment: e.name })}</caption>
          <thead className="text-xs text-muted-foreground">
            <tr>
              {(['When', 'Version', 'What changed', 'Approved by'] as const).map((head) => (
                <th
                  key={head}
                  scope="col"
                  className={`py-1 pe-4 text-start font-normal ${head === 'Version' ? 'max-sm:hidden' : ''}`}
                >
                  {t(head)}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {e.releases.map((release) => (
              <tr key={`${release.at}-${release.commit_sha}`} className="border-t align-baseline">
                <td className="py-1.5 pe-4 whitespace-nowrap max-sm:whitespace-normal">
                  <Time at={release.at} show="exact" className="max-sm:whitespace-normal" />
                </td>
                <td className="py-1.5 pe-4 max-sm:hidden">
                  <bdi className="font-mono text-xs">{shortSha(release.commit_sha)}</bdi>
                </td>
                <td className="py-1.5 pe-4 break-words">
                  {release.kind === 'rollback' ? t('Back to an earlier version') : <bdi>{release.message}</bdi>}
                </td>
                <td className="py-1.5">{approvedBy(release.approved_by, t)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : (
        <p className="text-muted-foreground">{t('No new version in this month.')}</p>
      )}
      {e.failed ? (
        <p className="text-muted-foreground">
          {e.failed === 1
            ? t('One attempt failed. The version before stayed in place.')
            : t('{count} attempts failed. The version before stayed in place.', { count: e.failed })}
        </p>
      ) : null}
    </div>
  )
}

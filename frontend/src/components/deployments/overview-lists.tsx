import Link from '@/components/app/link'
import { OctagonX, TriangleAlert } from 'lucide-react'

import { Person } from '@/components/app/person'
import { Section } from '@/components/app/section'
import { Time } from '@/components/app/time'
import { Written } from '@/components/app/written'
import { DeploymentBadge, EnvironmentBadge } from '@/components/deployments/badges'
import { useMovedRows } from '@/components/motion/use-moved-rows'
import { Button } from '@/components/ui/button'
import type { Attention, RecentDeployment } from '@/lib/api/schemas'
import { shortSha } from '@/lib/format'
import type { Plain, Text } from '@/lib/text/say'
import { useText } from '#text'

function Release({ sha }: { sha: string }) {
  return (
    <code dir="ltr" className="font-mono text-[0.8125rem]">
      {shortSha(sha)}
    </code>
  )
}

const TITLE: Record<Attention['kind'], Plain> = {
  alert: 'Alert',
  failed: 'The last deployment did not work',
  silent: 'The server is silent'
}

export function AttentionList({ items }: { items: Attention[] }) {
  const t = useText()
  if (!items.length) return null
  return (
    <Section id="attention" title={t('Needs a look')}>
      <ul className="divide-y rounded-xl border">
        {items.map((item) => {
          const bad = item.kind !== 'silent'
          const Icon = bad ? OctagonX : TriangleAlert
          const place = `/projects/${item.project_id}/environments/${item.environment.id}`
          const href =
            item.kind === 'failed'
              ? `/projects/${item.project_id}/deployments/${item.deployment_id}`
              : `${place}${item.kind === 'alert' ? '?tab=alerts' : ''}`
          return (
            <li
              key={`${item.environment.id}${item.kind}${item.since}${item.text}`}
              className="grid grid-cols-[1.25rem_minmax(0,1fr)] gap-x-3 gap-y-2 p-4 sm:grid-cols-[1.25rem_minmax(0,1fr)_auto]"
            >
              <Icon className={bad ? 'mt-0.5 size-5 text-destructive' : 'mt-0.5 size-5 text-warning'} aria-hidden />
              <div className="min-w-0 space-y-1">
                <h3 className="flex flex-wrap items-center gap-x-2 gap-y-1 font-medium">
                  {t(TITLE[item.kind])}
                  <bdi className="font-normal text-muted-foreground">{item.project_name}</bdi>
                  <EnvironmentBadge {...item.environment} />
                </h3>
                <Written as="p" text={t.known(item.text)} className="max-w-prose text-sm break-words" />
                <p className="text-xs text-muted-foreground">{t.rich('Since {time}', { time: <Time at={item.since} /> })}</p>
              </div>
              <Button asChild variant="outline" className="max-sm:col-start-2 max-sm:w-fit">
                <Link href={href}>
                  {t('Look at it')}
                  <span className="sr-only">: {t.list([t(TITLE[item.kind]), item.project_name, item.environment.name])}</span>
                </Link>
              </Button>
            </li>
          )
        })}
      </ul>
    </Section>
  )
}

const KIND = {
  release: '{place}: release {commit}',
  promotion: '{place}: promotion of {commit}',
  rollback: '{place}: way back to {commit}'
} as const satisfies Record<RecentDeployment['kind'], Text>

export function RecentChanges({ deployments }: { deployments: RecentDeployment[] }) {
  const t = useText()
  const rows = useMovedRows<HTMLOListElement>(deployments.map(({ id }) => id).join())
  if (!deployments.length) return null
  return (
    <Section id="recent" title={t('Recent changes')}>
      <ol ref={rows} className="divide-y rounded-xl border">
        {deployments.map((d) => (
          <li
            key={d.id}
            data-row={d.id}
            className="grid items-center gap-x-4 gap-y-1 px-4 py-2.5 text-sm max-lg:grid-cols-[minmax(0,1fr)_auto] lg:grid-cols-[8rem_minmax(0,1fr)_14rem_11rem]"
          >
            <span className="text-muted-foreground max-lg:order-3">
              <Time at={d.created_at} />
            </span>
            <Link href={`/projects/${d.project_id}/deployments/${d.id}`} className="min-w-0 py-0.5 break-words hover:underline">
              {t.rich(KIND[d.kind], {
                place: <bdi>{t.list([d.project_name, d.environment.name])}</bdi>,
                commit: <Release sha={d.commit_sha} />
              })}
            </Link>
            <span className="min-w-0 max-lg:order-4 max-lg:justify-self-end">
              <Person actor={d.requested_by} className="text-muted-foreground" />
            </span>
            <span className="max-lg:justify-self-end">
              <DeploymentBadge status={d.status} moving={!d.terminal} />
            </span>
          </li>
        ))}
      </ol>
    </Section>
  )
}

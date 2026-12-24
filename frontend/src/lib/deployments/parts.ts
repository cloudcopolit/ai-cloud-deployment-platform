import type { Deployment, PlanComponent } from '@/lib/api/schemas'
import { ENGLISH, type Say } from '@/lib/text/say'
import { endedText } from './status'

/**
 * How far a part of the application is, from what the steps of the deployment reported and from
 * nothing else: no clock and no guess. `none`: the plan says nothing about this part.
 */
export type PartState = 'none' | 'unchanged' | 'planned' | 'making' | 'made' | 'waits' | 'starts' | 'runs' | 'failed' | 'stopped'

export type PartNews = {
  state: PartState
  note?: string
  /** what of the plan belongs to it, and whether it is there */
  resources: { address: string; action: string; there: boolean; refused: boolean }[]
}

type Told = Pick<Deployment, 'status' | 'steps' | 'plan_summary'>

const list = (value: unknown): string[] => (Array.isArray(value) ? value.map(String) : [])

const MODULE_OF: Record<string, string> = {
  cloudfront: 'edge',
  acm: 'address',
  route53: 'address',
  alb: 'balancer',
  nlb: 'balancer',
  rds: 'database',
  elasticache: 'cache',
  efs: 'folders',
  vpc: 'network'
}
const TYPE_OF: Record<string, string> = {
  secrets_manager: 'aws_secretsmanager_secret',
  cloudwatch: 'aws_cloudwatch_log_group',
  service_connect: 'aws_service_discovery_http_namespace'
}

/** Whether a resource of the plan belongs to a part of the design. The names are those of our own
 *  stack (infrastructure/opentofu/stacks/web-app). */
export function belongsTo(address: string, part: PlanComponent): boolean {
  const where = /^module\.(\w+)/.exec(address)?.[1]
  const name = /\["([^"]+)"\]$/.exec(address)?.[1]
  if (part.type === 'ecs_service') return where === 'services' && (name === part.id || Boolean(name?.startsWith(`${part.id}/`)))
  if (part.type === 'bucket') return where === 'buckets' && (name === part.id || `bucket-${name}` === part.id)
  if (part.type in TYPE_OF) return address.includes(`${TYPE_OF[part.type]}.`) && where !== 'database'
  return part.type in MODULE_OF && where === MODULE_OF[part.type]
}

const ENTRANCE = new Set(['cloudfront', 'alb'])

export function partNews(deployment: Told, parts: PlanComponent[], t: Say = ENGLISH): Map<string, PartNews> {
  const step = (type: string) => deployment.steps.find((one) => one.step_type === type)
  const [apply, release, rollout, visit] = ['APPLY', 'RELEASE', 'ROLLOUT', 'HEALTH_CHECK'].map(step)
  const said = apply?.output_data ?? {}
  const [working, finished, refused] = [list(said.working_on), list(said.finished), list(said.refused)].map((all) => new Set(all))
  const applied = apply?.status === 'SUCCESS' || apply?.status === 'SKIPPED'
  const planned = (deployment.plan_summary?.resources ?? []).filter((one) => one.action !== 'delete')
  const stopped = deployment.status === 'FAILED' || deployment.status === 'TIMED_OUT'

  const made = (part: PlanComponent): PartNews => {
    const resources = planned
      .filter((one) => belongsTo(one.address, part))
      .map(({ address, action }) => ({
        address,
        action,
        there: applied || finished.has(address),
        refused: refused.has(address)
      }))
    const state = (): PartState => {
      if (!resources.length)
        return part.type in MODULE_OF || part.type in TYPE_OF || part.type === 'ecs_service' ? 'unchanged' : 'none'
      if (resources.some((one) => one.refused)) return 'failed'
      // a deployment from before this was reported: some of it may be there, and nobody can say which
      if (!applied && stopped && apply?.status === 'FAILED' && !Array.isArray(said.finished)) return 'none'
      if (resources.every((one) => one.there)) return 'made'
      if (apply?.status !== 'RUNNING') return stopped ? 'stopped' : 'planned'
      return resources.some((one) => one.there || working.has(one.address)) ? 'making' : 'planned'
    }
    return { state: state(), resources }
  }

  const containers = parts.filter((part) => part.type === 'ecs_service').length

  /** A container that was made does not run yet. */
  const runs = (part: PlanComponent, before: PartNews): PartNews => {
    const as = (state: PartState, note?: string): PartNews => ({ ...before, state, note })
    if (!applied || !rollout) return before
    // a release command waits for some containers, such as a store, and they start before the others
    const early = rollout.status !== 'RUNNING' && rollout.status !== 'SUCCESS' && rollout.status !== 'FAILED'
    const { ready, starting, waiting, trying_again, failed, rolled_back } = (early ? release : rollout)?.output_data ?? {}
    const again = Number((trying_again as Record<string, unknown> | undefined)?.[part.id] ?? 0)
    const starts = () => as('starts', again ? endedText(again, t) : undefined)
    if (early) {
      if (failed === part.id) return as('failed')
      if (list(ready).includes(part.id)) return as('runs')
      if (stopped) return as('stopped')
      return list(starting).includes(part.id) ? starts() : as('waits')
    }
    if (rollout.status === 'SUCCESS') return as('runs')
    if (rollout.status === 'FAILED') {
      if (failed === part.id || containers === 1) return as('failed')
      // a release is all or nothing: the others went back to the one before
      if (rolled_back === true) return as('unchanged', t('the release before runs'))
      if (list(ready).includes(part.id)) return as('runs')
      return as(failed ? 'stopped' : 'none')
    }
    if (list(ready).includes(part.id)) return as('runs')
    if (list(waiting).includes(part.id)) return as('waits')
    if (list(starting).includes(part.id)) return starts()
    // before its first word, and for an application of one container, which is not listed by name
    return as(containers === 1 ? 'starts' : 'waits')
  }

  return new Map(
    parts.map((part) => {
      const news = made(part)
      if (part.type === 'ecs_service') return [part.id, runs(part, news)]
      if (ENTRANCE.has(part.type) && visit?.status === 'FAILED')
        return [part.id, { ...news, state: 'failed', note: t('does not answer') }]
      return [part.id, news]
    })
  )
}

/** Whether a request can pass here: it stood there before, or it does now. */
export const isThere = (state: PartState) => state === 'made' || state === 'runs' || state === 'unchanged'

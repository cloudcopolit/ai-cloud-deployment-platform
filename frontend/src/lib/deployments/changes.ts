import type { AWS_ICONS } from '@/lib/aws-icons/manifest'
import type { Deployment, PlanSummary } from '@/lib/api/schemas'
import { ENGLISH, type Plain, type Say } from '@/lib/text/say'

/** An older plan says less about its resources. */
type Resource = Pick<PlanSummary['resources'][number], 'address' | 'type' | 'action'> & Partial<PlanSummary['resources'][number]>
export type Action = 'delete' | 'replace' | 'update' | 'create'

/**
 * What a removal or a replacement does to people, worst first. "routine" is work every release
 * does (a new task definition): calling that dangerous would teach people to look away.
 */
export type Impact = 'data' | 'outage' | 'access' | 'routine'

type Loss = { impact: Impact; text: Plain }
type Kind = {
  title: Plain
  icon?: keyof typeof AWS_ICONS
  gone: Loss
  replaced: Loss
}

const routine = (text: Plain): Loss => ({ impact: 'routine', text })
const outage = (text: Plain): Loss => ({ impact: 'outage', text })
const data = (text: Plain): Loss => ({ impact: 'data', text })
const access = (text: Plain): Loss => ({ impact: 'access', text })

const NETWORK = outage('Parts of the application cannot reach each other until this is back.')
const SCALING = outage('The number of copies no longer follows the load.')
const DOOR = access('What may talk to what changes. Check that nothing you use loses its way in.')

/** Every type a plan of CloudPilot can hold (ALLOWED_TYPES in backend/app/deploy/policy.py). */
const KINDS: Record<string, Kind> = {
  aws_db_instance: {
    title: 'Database',
    icon: 'rds',
    gone: data('The database and everything stored in it are deleted.'),
    replaced: data('The database is deleted and an empty one takes its place.')
  },
  aws_elasticache_replication_group: {
    title: 'Cache',
    icon: 'elasticache',
    gone: data('Everything in the cache is lost: sessions, queues and counters kept only there.'),
    replaced: data('An empty cache takes its place. Sessions, queues and counters kept only there are lost.')
  },
  aws_secretsmanager_secret: {
    title: 'Secret',
    icon: 'secrets_manager',
    gone: data('Services that read this secret do not start without it.'),
    replaced: data('The secret gets a new address. Anything outside CloudPilot that reads the old one stops working.')
  },
  aws_cloudwatch_log_group: {
    title: 'Logs',
    icon: 'cloudwatch',
    gone: data('The stored logs are deleted.'),
    replaced: data('The stored logs are deleted and recording starts again.')
  },
  aws_ecs_service: {
    title: 'Service',
    icon: 'ecs_service',
    gone: outage('The service stops and does not come back.'),
    replaced: outage('The service stops before the new one starts, so visitors see errors in between.')
  },
  aws_ecs_cluster: {
    title: 'Cluster',
    icon: 'ecs_service',
    gone: outage('Everything that runs in it stops.'),
    replaced: outage('Everything that runs in it stops and starts again.')
  },
  aws_ecs_task_definition: {
    title: 'Task definition',
    icon: 'fargate',
    gone: routine('An old description of the container; nothing runs from it any more.'),
    replaced: routine('Every release writes a new one. The running copies are exchanged one by one.')
  },
  aws_cloudfront_distribution: {
    title: 'Public address',
    icon: 'cloudfront',
    gone: outage('The address of the application stops working.'),
    replaced: outage('The application gets another address. Links and DNS records to the old one stop working.')
  },
  aws_cloudfront_vpc_origin: {
    title: 'Way from CloudFront to the services',
    icon: 'cloudfront',
    gone: outage('Visitors no longer reach the services.'),
    replaced: outage('Visitors get errors until the new way is ready.')
  },
  aws_cloudfront_function: {
    title: 'Rule for requests',
    icon: 'cloudfront',
    gone: access('Requests are no longer checked by this rule, for example who may open a private environment.'),
    replaced: access('Requests are checked by a new rule from now on.')
  },
  aws_cloudfront_origin_access_control: {
    title: 'Access to the files of the site',
    icon: 'cloudfront',
    gone: outage('CloudFront can no longer read the files of the site.'),
    replaced: outage('The files of the site cannot be read until the new one is in place.')
  },
  aws_lb: {
    title: 'Load balancer',
    icon: 'alb',
    gone: outage('Visitors no longer reach the services.'),
    replaced: outage('Visitors get errors until the new one is ready.')
  },
  aws_lb_target_group: { title: 'Group of running copies', icon: 'alb', gone: NETWORK, replaced: NETWORK },
  aws_lb_listener: { title: 'Port of the load balancer', icon: 'alb', gone: NETWORK, replaced: NETWORK },
  aws_vpc: { title: 'Private network', icon: 'vpc', gone: NETWORK, replaced: NETWORK },
  aws_internet_gateway: { title: 'Way out to the internet', icon: 'vpc', gone: NETWORK, replaced: NETWORK },
  aws_subnet: { title: 'Part of the network', icon: 'vpc', gone: NETWORK, replaced: NETWORK },
  aws_route_table: { title: 'Routes', icon: 'vpc', gone: NETWORK, replaced: NETWORK },
  aws_route: { title: 'Route', icon: 'vpc', gone: NETWORK, replaced: NETWORK },
  aws_route_table_association: { title: 'Link to the routes', icon: 'vpc', gone: NETWORK, replaced: NETWORK },
  aws_security_group: { title: 'Firewall', icon: 'vpc', gone: DOOR, replaced: DOOR },
  aws_vpc_security_group_ingress_rule: { title: 'Who may connect', icon: 'vpc', gone: DOOR, replaced: DOOR },
  aws_vpc_security_group_egress_rule: { title: 'Where it may connect to', icon: 'vpc', gone: DOOR, replaced: DOOR },
  aws_iam_role: { title: 'Role', icon: 'users', gone: DOOR, replaced: DOOR },
  aws_iam_role_policy: { title: 'Rights of a role', icon: 'users', gone: DOOR, replaced: DOOR },
  aws_iam_role_policy_attachment: { title: 'Rights of a role', icon: 'users', gone: DOOR, replaced: DOOR },
  aws_appautoscaling_target: { title: 'Limits for the number of copies', icon: 'ecs_service', gone: SCALING, replaced: SCALING },
  aws_appautoscaling_policy: { title: 'Rule for the number of copies', icon: 'ecs_service', gone: SCALING, replaced: SCALING },
  aws_cloudwatch_metric_alarm: {
    title: 'Alarm',
    icon: 'cloudwatch',
    gone: routine('Nobody is told about this any more.'),
    replaced: routine('The alarm is made again and starts from zero.')
  },
  aws_sns_topic: {
    title: 'Way alarms take to CloudPilot',
    icon: 'cloudwatch',
    gone: routine('Alarms no longer reach CloudPilot.'),
    replaced: routine('Alarms take a new way to CloudPilot.')
  },
  aws_sns_topic_subscription: {
    title: 'Way alarms take to CloudPilot',
    icon: 'cloudwatch',
    gone: routine('Alarms no longer reach CloudPilot.'),
    replaced: routine('Alarms take a new way to CloudPilot.')
  },
  aws_db_subnet_group: { title: 'Place of the database', icon: 'rds', gone: NETWORK, replaced: NETWORK },
  aws_elasticache_subnet_group: { title: 'Place of the cache', icon: 'elasticache', gone: NETWORK, replaced: NETWORK },
  aws_db_parameter_group: {
    title: 'Settings of the database',
    icon: 'rds',
    gone: outage('The database goes back to its standard settings.'),
    replaced: outage('The database may restart to take its new settings.')
  },
  aws_secretsmanager_secret_version: {
    title: 'Value of a secret',
    icon: 'secrets_manager',
    gone: routine('An old value; the current one stays.'),
    replaced: routine('The value is written again. It is never shown here.')
  },
  aws_s3_bucket: {
    title: 'Bucket for files',
    icon: 's3',
    gone: data('The bucket and every file in it are deleted.'),
    replaced: data('The bucket is deleted and an empty one takes its place.')
  },
  aws_s3_bucket_policy: { title: 'Who may read the bucket', icon: 's3', gone: DOOR, replaced: DOOR },
  aws_s3_bucket_public_access_block: {
    title: 'Lock against public access',
    icon: 's3',
    gone: access('Nothing stops the files from being made public any more.'),
    replaced: access('For a moment nothing stops the files from being made public.')
  },
  aws_s3_bucket_ownership_controls: { title: 'Owner of new files', icon: 's3', gone: DOOR, replaced: DOOR },
  aws_s3_bucket_server_side_encryption_configuration: {
    title: 'Encryption of the bucket',
    icon: 's3',
    gone: routine('New files are encrypted with the standard key of S3.'),
    replaced: routine('Files that are there keep their encryption.')
  },
  aws_s3_bucket_cors_configuration: {
    title: 'Pages that may use the bucket',
    icon: 's3',
    gone: outage('Browsers can no longer send files to the bucket directly.'),
    replaced: outage('For a moment browsers cannot send files to the bucket directly.')
  },
  aws_efs_file_system: {
    title: 'Shared folders',
    gone: data('The folders and every file in them are deleted.'),
    replaced: data('The folders are deleted and empty ones take their place.')
  },
  aws_efs_access_point: {
    title: 'Folder of a service',
    gone: outage('The service that uses this folder does not start without it.'),
    replaced: outage('The service that uses this folder starts again. The files stay.')
  },
  aws_efs_mount_target: { title: 'Way to the shared folders', gone: NETWORK, replaced: NETWORK },
  aws_efs_backup_policy: {
    title: 'Backups of the shared folders',
    gone: data('No new backups of the folders are made.'),
    replaced: routine('The rule for backups is written again.')
  },
  aws_service_discovery_http_namespace: {
    title: 'Private names of the services',
    icon: 'ecs_service',
    gone: outage('The services no longer find each other by name.'),
    replaced: outage('The services do not find each other by name until they have started again.')
  },
  aws_nat_gateway: {
    title: 'Way out to the internet',
    icon: 'vpc',
    gone: outage('The services no longer reach anything outside AWS.'),
    replaced: outage('The services do not reach anything outside AWS until the new one is ready.')
  },
  aws_eip: {
    title: 'Fixed address for the way out',
    icon: 'vpc',
    gone: access('Partners who let in only this address no longer let the application in.'),
    replaced: access('The application calls others from a new address. Partners who let in only the old one have to change it.')
  },
  aws_vpc_endpoint: { title: 'Private way to S3', icon: 'vpc', gone: NETWORK, replaced: NETWORK },
  random_password: {
    title: 'Generated password',
    gone: routine('It is no longer used.'),
    replaced: access('A new password is generated. Anything outside CloudPilot that uses the old one stops working.')
  },
  random_id: {
    title: 'Generated name',
    gone: routine('Part of a name; nothing depends on it.'),
    replaced: routine('Part of a name; nothing depends on it.')
  },
  // on the customer's own server (backend/app/servers/plan.py)
  container: {
    title: 'Container',
    gone: outage('It stops and does not come back. Its files stay until the environment is destroyed.'),
    replaced: outage('It stops before the new one starts.')
  },
  volume: {
    title: 'Files',
    gone: data('The files are deleted.'),
    replaced: data('The files are deleted and an empty place takes their place.')
  },
  address: {
    title: 'Address',
    gone: outage('The address of the application stops working.'),
    replaced: outage('The application gets another address.')
  },
  program: {
    title: 'Program',
    gone: outage('What needs it stops.'),
    replaced: outage('What needs it stops for a moment.')
  }
}

/** A type nobody described is treated as serious, never as harmless. */
const UNKNOWN: Kind = {
  title: 'Resource',
  gone: outage('CloudPilot has no description of what this takes away. Look at it before you approve.'),
  replaced: outage('CloudPilot has no description of what this interrupts. Look at it before you approve.')
}

export const DESCRIBED_TYPES = new Set(Object.keys(KINDS))

export type Change = {
  address: string
  type: string
  action: Action
  title: string
  /** which one, when there are several: the service "web" */
  name: string | null
  icon?: keyof typeof AWS_ICONS
  /** only for what is removed or replaced */
  loss: Loss | null
  /** people on the internet can reach it */
  exposed: boolean
  /** names of the settings that force a replacement */
  because: string[]
}

const IMPACT: Impact[] = ['data', 'outage', 'access', 'routine']
const ACTIONS: Action[] = ['delete', 'replace', 'update', 'create']

function actionOf(action: string): Action {
  return (ACTIONS as string[]).includes(action) ? (action as Action) : 'update'
}

export function describe(resource: Resource, access: Deployment['access']): Change {
  const kind = KINDS[resource.type] ?? UNKNOWN
  const action = actionOf(resource.action)
  const quoted = /\["([^"]+)"\]$/.exec(resource.address)?.[1]
  // a plan for a server already writes its addresses for people
  const own = resource.address.startsWith('module.') || resource.type.startsWith('aws_') || resource.type.startsWith('random_')
  return {
    ...resource,
    action,
    title: own ? kind.title : resource.address,
    name: own ? (quoted ?? null) : null,
    icon: kind.icon,
    loss: action === 'delete' ? kind.gone : action === 'replace' ? kind.replaced : null,
    exposed: resource.exposed || (resource.type === 'aws_cloudfront_distribution' && access === 'public' && action !== 'delete'),
    because: resource.because ?? []
  }
}

export type Changes = {
  /** removed or replaced, and somebody will notice; worst first */
  dangerous: Change[]
  /** replaced on every release */
  routine: Change[]
  exposed: Change[]
  changed: Change[]
  added: Change[]
}

/** The order in which a person should read a plan. Each resource is in exactly one group. */
export function groupChanges(resources: Resource[], reach: Deployment['access']): Changes {
  const all = resources.map((resource) => describe(resource, reach))
  const losing = all.filter((change) => change.loss)
  const rest = all.filter((change) => !change.loss)
  const rank = (change: Change) => IMPACT.indexOf(change.loss?.impact ?? 'routine') * 10 + ACTIONS.indexOf(change.action)
  return {
    dangerous: losing.filter((c) => c.loss?.impact !== 'routine').sort((a, b) => rank(a) - rank(b)),
    routine: losing.filter((c) => c.loss?.impact === 'routine'),
    exposed: rest.filter((c) => c.exposed),
    changed: rest.filter((c) => !c.exposed && c.action === 'update'),
    added: rest.filter((c) => !c.exposed && c.action === 'create')
  }
}

export type Counts = { removed: number; replaced: number; changed: number; added: number; exposed: number }

/** Counted from the list itself, so that the numbers and the list cannot differ. */
export function countChanges(changes: Changes): Counts {
  const losing = [...changes.dangerous, ...changes.routine]
  return {
    removed: losing.filter((c) => c.action === 'delete').length,
    replaced: losing.filter((c) => c.action === 'replace').length,
    changed: changes.changed.length + changes.exposed.filter((c) => c.action === 'update').length,
    added: changes.added.length + changes.exposed.filter((c) => c.action === 'create').length,
    exposed: changes.exposed.length
  }
}

/** "1 removed, 4 changed": only what there is. */
export function countsText(
  counts: { removed: number; replaced: number; changed: number; added: number },
  t: Say = ENGLISH
): string {
  const parts = [
    [counts.removed, '{count} removed'],
    [counts.replaced, '{count} replaced'],
    [counts.changed, '{count} changed'],
    [counts.added, '{count} new']
  ] as const
  const there = parts.filter(([count]) => count > 0).map(([count, text]) => t(text, { count }))
  return t.list(there) || t('no change')
}

/** The name people get for an address of the infrastructure: "Service api" for aws_ecs_service.this["api"]. */
export function resourceName(address: string, t: Say = ENGLISH): string {
  const kind = KINDS[/\b(aws_\w+|random_\w+)\./.exec(address)?.[1] ?? ''] ?? UNKNOWN
  const name = /\["([^"]+)"\]$/.exec(address)?.[1]
  return name ? `${t(kind.title)} ${name}` : t(kind.title)
}

/** What the rules of a plan say (backend/app/deploy/policy.py) where the sentence holds a value. */
const RULES: [RegExp, (found: string[], t: Say) => string][] = [
  [/^Everything is created in ([\w-]+)\.$/, ([region], t) => t('Everything is created in {region}.', { region })],
  [
    /^About (\$[\d.,]+) a month; the budget is (\$[\d.,]+)\.$/,
    ([price, budget], t) => t('About {price} a month; the budget is {budget}.', { price, budget })
  ],
  [
    /^(\d+) of (\d+) networks are in use in ([\w-]+)\.$/,
    ([used, most, region], t) => t('{used} of {most} networks are in use in {region}.', { used, most, region })
  ],
  [/^([A-Z][^:]+): (.+)$/, ([what, where], t) => `${t.known(what)}: ${where}`]
]

/** The message of a rule names resources by their address; people get the name the plan uses. */
export function ruleText(message: string, resources: Resource[], t: Say = ENGLISH): string {
  if (t.known(message) !== message) return t.known(message)
  const [form, say] = RULES.find(([pattern]) => pattern.test(message)) ?? []
  const said = form && say ? say(form.exec(message)?.slice(1) ?? [], t) : message
  return resources
    .filter((resource) => message.includes(resource.address))
    .toSorted((a, b) => b.address.length - a.address.length)
    .reduce((text, resource) => {
      const { title, name } = describe(resource, 'private')
      return text.replaceAll(resource.address, `${t.known(title)}${name ? ` ${name}` : ''}`)
    }, said)
}

/** The plan in one sentence, danger first. */
export function planSentence(changes: Changes, t: Say = ENGLISH): string {
  const lost = changes.dangerous.filter((c) => c.loss?.impact === 'data').length
  const { removed, replaced, changed, added } = countChanges({ ...changes, routine: [] })
  if (lost === 1) return t('This plan deletes data in one place. Read that first.')
  if (lost) return t('This plan deletes data in {count} places. Read those first.', { count: lost })
  const losses = [
    removed ? (removed === 1 ? t('removes 1 resource') : t('removes {count} resources', { count: removed })) : '',
    replaced ? (replaced === 1 ? t('replaces 1 resource') : t('replaces {count} resources', { count: replaced })) : ''
  ].filter(Boolean)
  if (losses.length) return t('This plan {changes}. No stored data is deleted.', { changes: t.and(losses) })
  if (changed + added) return t('Nothing is removed and no stored data is deleted.')
  return t('Only the version of the application changes.')
}

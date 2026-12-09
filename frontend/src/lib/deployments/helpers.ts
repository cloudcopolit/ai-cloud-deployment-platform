import type { Deployment, DeploymentEnvironment } from '@/lib/api/schemas'

export const ACTIVE_DEPLOYMENT_STATUSES = new Set([
  'QUEUED',
  'PLANNING',
  'APPLY_QUEUED',
  'APPLYING',
  'VERIFYING',
  'DESTROY_QUEUED',
  'DESTROYING'
])

export const IN_FLIGHT_PLAN_STATUSES = new Set(['QUEUED', 'PLANNING', 'AWAITING_APPROVAL', 'APPLYING'])

export const ROLLBACKABLE_STATUSES = new Set(['FAILED', 'TIMED_OUT', 'DESTROY_FAILED'])

export type DeploymentHistoryFilter = 'all' | 'staging' | 'production' | 'failed'

export function environmentLabel(env: DeploymentEnvironment | string): string {
  return env.toUpperCase()
}

export function shortId(id: string): string {
  return id.slice(0, 8)
}

export function shortDigest(imageUri: string | null | undefined): string {
  if (!imageUri) return '—'
  const idx = imageUri.indexOf('@sha256:')
  if (idx === -1) return imageUri
  const digest = imageUri.slice(idx + 1)
  return `${digest.slice(0, 19)}…`
}

export function hasInFlightPromotion(sourceId: string, allDeployments: Deployment[]): boolean {
  return allDeployments.some(
    (item) =>
      item.promoted_from_id === sourceId &&
      item.environment === 'production' &&
      IN_FLIGHT_PLAN_STATUSES.has(item.status)
  )
}

export function canPromoteToProduction(
  deployment: Deployment,
  canAdmin: boolean,
  allDeployments: Deployment[]
): boolean {
  return (
    canAdmin &&
    deployment.environment === 'staging' &&
    deployment.status === 'SUCCESS' &&
    !hasInFlightPromotion(deployment.id, allDeployments)
  )
}

export function isUnhealthyOrFailed(deployment: Deployment): boolean {
  if (ACTIVE_DEPLOYMENT_STATUSES.has(deployment.status)) return false
  return ROLLBACKABLE_STATUSES.has(deployment.status) || deployment.health?.passed === false
}

export function canPlanRollback(deployment: Deployment, canAdmin: boolean): boolean {
  return canAdmin && isUnhealthyOrFailed(deployment)
}

export function rollbackCandidates(deployment: Deployment, allDeployments: Deployment[]): Deployment[] {
  return allDeployments
    .filter(
      (item) =>
        item.id !== deployment.id &&
        item.project_id === deployment.project_id &&
        item.environment === deployment.environment &&
        item.aws_account_id === deployment.aws_account_id &&
        item.status === 'SUCCESS' &&
        Boolean(item.image_uri)
    )
    .sort((a, b) => Date.parse(b.created_at) - Date.parse(a.created_at))
}

export function filterDeployments(
  deployments: Deployment[],
  filter: DeploymentHistoryFilter
): Deployment[] {
  if (filter === 'all') return deployments
  if (filter === 'staging') return deployments.filter((d) => d.environment === 'staging')
  if (filter === 'production') return deployments.filter((d) => d.environment === 'production')
  return deployments.filter((d) => isUnhealthyOrFailed(d) || d.status === 'BLOCKED')
}

export function buildCreateDeploymentPayload(input: {
  architectureVersionId: string
  awsAccountId: string
  imageUri: string
  cidrText: string
  environment: 'staging' | 'production'
  isPublic?: boolean
}) {
  return {
    architecture_version_id: input.architectureVersionId,
    aws_account_id: input.awsAccountId,
    image_uri: input.imageUri.trim(),
    ingress_cidrs: input.cidrText
      .split(',')
      .map((c) => c.trim())
      .filter(Boolean),
    environment: input.environment,
    public: input.isPublic ?? false
  }
}

import { describe, expect, it } from 'vitest'

import { DeploymentSchema, type Deployment } from '@/lib/api/schemas'
import {
  buildCreateDeploymentPayload,
  canPlanRollback,
  canPromoteToProduction,
  environmentLabel,
  filterDeployments,
  hasInFlightPromotion,
  rollbackCandidates,
  shortDigest,
  shortId
} from '@/lib/deployments/helpers'

function makeDeployment(overrides: Partial<Deployment> = {}): Deployment {
  return DeploymentSchema.parse({
    id: '11111111-1111-1111-1111-111111111111',
    project_id: '22222222-2222-2222-2222-222222222222',
    repository_id: '33333333-3333-3333-3333-333333333333',
    architecture_version_id: '44444444-4444-4444-4444-444444444444',
    aws_account_id: '55555555-5555-5555-5555-555555555555',
    status: 'SUCCESS',
    environment: 'staging',
    promoted_from_id: null,
    rolled_back_from_id: null,
    rollback_target_id: null,
    created_at: '2026-12-08T10:00:00Z',
    started_at: '2026-12-08T10:01:00Z',
    completed_at: '2026-12-08T10:05:00Z',
    error_code: null,
    error_message: null,
    created_by: '66666666-6666-6666-6666-666666666666',
    image_uri: '123456789012.dkr.ecr.us-east-1.amazonaws.com/api@sha256:' + 'a'.repeat(64),
    ingress_cidrs: ['203.0.113.7/32'],
    region: 'us-east-1',
    plan_hash: 'b'.repeat(64),
    plan_summary: null,
    cost_estimate: null,
    policy_results: null,
    outputs: null,
    health: null,
    destroy_check: null,
    sessions: [],
    live_endpoint: 'http://alb.example.com',
    terminal: true,
    steps: [],
    approval: null,
    resources: [],
    ...overrides
  })
}

describe('deployment environment, promotion, and rollback helpers', () => {
  it('parses environment and lineage fields and defaults environment to staging', () => {
    const d = makeDeployment({
      environment: 'production',
      promoted_from_id: 'aaaaaaaa-1111-1111-1111-111111111111',
      rolled_back_from_id: 'bbbbbbbb-1111-1111-1111-111111111111',
      rollback_target_id: 'cccccccc-1111-1111-1111-111111111111'
    })
    expect(d.environment).toBe('production')
    expect(d.promoted_from_id).toBe('aaaaaaaa-1111-1111-1111-111111111111')
    expect(d.rolled_back_from_id).toBe('bbbbbbbb-1111-1111-1111-111111111111')
    expect(d.rollback_target_id).toBe('cccccccc-1111-1111-1111-111111111111')
    expect(environmentLabel(d.environment)).toBe('PRODUCTION')
    expect(environmentLabel('staging')).toBe('STAGING')
    expect(shortId(d.id)).toBe('11111111')
    expect(shortDigest(d.image_uri)).toMatch(/^sha256:a+…$/)
  })

  it('includes explicit environment in create payload', () => {
    const stagingPayload = buildCreateDeploymentPayload({
      architectureVersionId: 'v1',
      awsAccountId: 'acc1',
      imageUri: ' 123456789012.dkr.ecr.us-east-1.amazonaws.com/api@sha256:' + 'a'.repeat(64) + ' ',
      cidrText: '203.0.113.7/32, 198.51.100.0/24',
      environment: 'staging'
    })
    expect(stagingPayload.environment).toBe('staging')
    expect(stagingPayload.ingress_cidrs).toEqual(['203.0.113.7/32', '198.51.100.0/24'])

    const prodPayload = buildCreateDeploymentPayload({
      architectureVersionId: 'v1',
      awsAccountId: 'acc1',
      imageUri: '123456789012.dkr.ecr.us-east-1.amazonaws.com/api@sha256:' + 'a'.repeat(64),
      cidrText: '203.0.113.7/32',
      environment: 'production'
    })
    expect(prodPayload.environment).toBe('production')
    expect(prodPayload.public).toBe(false)
    const publicPayload = buildCreateDeploymentPayload({
      architectureVersionId: 'v',
      awsAccountId: 'a',
      imageUri: 'img',
      cidrText: '203.0.113.7/32',
      environment: 'staging',
      isPublic: true
    })
    expect(publicPayload.public).toBe(true)
    expect(publicPayload.ingress_cidrs).toEqual(['203.0.113.7/32'])
  })

  it('controls promote button visibility by env, status, permission, and in-flight promotion', () => {
    const stagingSuccess = makeDeployment({ environment: 'staging', status: 'SUCCESS' })
    expect(canPromoteToProduction(stagingSuccess, true, [stagingSuccess])).toBe(true)
    expect(canPromoteToProduction(stagingSuccess, false, [stagingSuccess])).toBe(false)

    const prodSuccess = makeDeployment({ environment: 'production', status: 'SUCCESS' })
    expect(canPromoteToProduction(prodSuccess, true, [prodSuccess])).toBe(false)

    const inFlightProd = makeDeployment({
      id: '99999999-9999-9999-9999-999999999999',
      environment: 'production',
      status: 'AWAITING_APPROVAL',
      promoted_from_id: stagingSuccess.id
    })
    expect(hasInFlightPromotion(stagingSuccess.id, [stagingSuccess, inFlightProd])).toBe(true)
    expect(canPromoteToProduction(stagingSuccess, true, [stagingSuccess, inFlightProd])).toBe(false)
  })

  it('controls rollback visibility and selects compatible previous successful candidates', () => {
    const failed = makeDeployment({
      id: 'ffffffff-1111-1111-1111-111111111111',
      status: 'FAILED',
      created_at: '2026-12-08T12:00:00Z'
    })
    const active = makeDeployment({ status: 'APPLYING' })
    const healthy = makeDeployment({ status: 'SUCCESS', health: null })
    expect(canPlanRollback(failed, true)).toBe(true)
    expect(canPlanRollback(failed, false)).toBe(false)
    expect(canPlanRollback(active, true)).toBe(false)
    expect(canPlanRollback(healthy, true)).toBe(false)

    const olderGood = makeDeployment({
      id: 'aaaaaaaa-1111-1111-1111-111111111111',
      status: 'SUCCESS',
      created_at: '2026-12-08T09:00:00Z'
    })
    const newerGood = makeDeployment({
      id: 'bbbbbbbb-1111-1111-1111-111111111111',
      status: 'SUCCESS',
      created_at: '2026-12-08T11:00:00Z'
    })
    const prodGood = makeDeployment({
      id: 'cccccccc-1111-1111-1111-111111111111',
      environment: 'production',
      status: 'SUCCESS',
      created_at: '2026-12-08T11:30:00Z'
    })
    const candidates = rollbackCandidates(failed, [failed, olderGood, newerGood, prodGood])
    expect(candidates.map((c) => c.id)).toEqual([newerGood.id, olderGood.id])
  })

  it('filters deployment history by all, staging, production, and failed', () => {
    const sOk = makeDeployment({ id: '1', environment: 'staging', status: 'SUCCESS' })
    const pFail = makeDeployment({ id: '2', environment: 'production', status: 'FAILED' })
    const sBlock = makeDeployment({ id: '3', environment: 'staging', status: 'BLOCKED' })
    const list = [sOk, pFail, sBlock]
    expect(filterDeployments(list, 'all')).toHaveLength(3)
    expect(filterDeployments(list, 'staging').map((d) => d.id)).toEqual(['1', '3'])
    expect(filterDeployments(list, 'production').map((d) => d.id)).toEqual(['2'])
    expect(filterDeployments(list, 'failed').map((d) => d.id)).toEqual(['2', '3'])
  })
})

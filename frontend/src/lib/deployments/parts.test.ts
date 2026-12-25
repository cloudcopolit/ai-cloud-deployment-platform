import { describe, expect, it } from 'vitest'

import type { Deployment, PlanComponent } from '@/lib/api/schemas'
import { belongsTo, partNews } from './parts'

const part = (id: string, type: string) => ({ id, type, config: {}, depends_on: [], rationale: '' }) as PlanComponent
const PARTS = [
  part('cdn', 'cloudfront'),
  part('web', 'ecs_service'),
  part('worker', 'ecs_service'),
  part('db', 'rds'),
  part('registry', 'ecr')
]
const ADDRESSES = [
  'module.edge.aws_cloudfront_distribution.this',
  'module.services[0].aws_ecs_service.this["web"]',
  'module.services[0].aws_ecs_task_definition.this["web"]',
  'module.services[0].aws_ecs_service.this["worker"]',
  'module.database[0].aws_db_instance.this',
  'module.database[0].aws_db_subnet_group.this'
]

function news(steps: Record<string, [string, Record<string, unknown>?]>, status = 'APPLYING') {
  const told = {
    status,
    plan_summary: { resources: ADDRESSES.map((address) => ({ address, action: 'create', type: '' })) },
    steps: Object.entries(steps).map(([step_type, [state, output_data]]) => ({ step_type, status: state, output_data }))
  } as unknown as Deployment
  return Object.fromEntries([...partNews(told, PARTS)].map(([id, { state, note }]) => [id, note ? `${state}: ${note}` : state]))
}

describe('how far each part is', () => {
  it('knows whose resource it is', () => {
    expect(belongsTo('module.services[0].aws_appautoscaling_policy.this["web/cpu"]', PARTS[1]!)).toBe(true)
    expect(belongsTo('module.services[0].aws_ecs_service.this["web-admin"]', PARTS[1]!)).toBe(false)
    expect(belongsTo('module.buckets[0].aws_s3_bucket.this["files"]', part('bucket-files', 'bucket'))).toBe(true)
    expect(belongsTo('module.database[0].aws_secretsmanager_secret.this', part('secrets', 'secrets_manager'))).toBe(false)
  })

  it('waits as planned until somebody works on it', () => {
    expect(news({ APPLY: ['QUEUED'] })).toEqual({
      cdn: 'planned',
      web: 'planned',
      worker: 'planned',
      db: 'planned',
      registry: 'none'
    })
  })

  it('follows what AWS finished, piece by piece', () => {
    const output = { working_on: [ADDRESSES[4]], finished: [ADDRESSES[0], ADDRESSES[2], ADDRESSES[5]] }
    expect(news({ APPLY: ['RUNNING', output], ROLLOUT: ['QUEUED'] })).toEqual({
      cdn: 'made',
      web: 'making',
      worker: 'planned',
      db: 'making',
      registry: 'none'
    })
  })

  it('a container that was made does not run yet', () => {
    const rollout = { ready: ['web'], starting: ['worker'], waiting: [], trying_again: { worker: 2 } }
    expect(news({ APPLY: ['SUCCESS'], ROLLOUT: ['QUEUED'] })).toMatchObject({ web: 'waits', db: 'made' })
    expect(news({ APPLY: ['SUCCESS'], ROLLOUT: ['RUNNING', rollout] })).toMatchObject({
      web: 'runs',
      worker: 'starts: ended 2 times'
    })
    expect(news({ APPLY: ['SUCCESS'], ROLLOUT: ['RUNNING'] })).toMatchObject({ web: 'waits' })
    expect(news({ APPLY: ['SUCCESS'], ROLLOUT: ['SUCCESS'] }, 'SUCCESS')).toMatchObject({ web: 'runs', worker: 'runs' })
  })

  it('a release command waits for some, and the others wait for it', () => {
    const release = (state: string, output: Record<string, unknown>, status = 'APPLYING') =>
      news({ APPLY: ['SUCCESS'], RELEASE: [state, output], ROLLOUT: ['QUEUED'] }, status)
    expect(release('RUNNING', { ready: [], starting: ['worker'], waiting: [] })).toMatchObject({ web: 'waits', worker: 'starts' })
    expect(release('RUNNING', { ready: ['worker'], command: 'migrate' })).toMatchObject({ web: 'waits', worker: 'runs' })
    expect(release('FAILED', { ready: ['web'], failed: 'worker' }, 'FAILED')).toMatchObject({ web: 'runs', worker: 'failed' })
    expect(release('FAILED', { exit_code: 1 }, 'FAILED')).toMatchObject({ web: 'stopped', worker: 'stopped' })
  })

  it('names the container that failed, and only that one', () => {
    const failed = (output: Record<string, unknown>) => news({ APPLY: ['SUCCESS'], ROLLOUT: ['FAILED', output] }, 'FAILED')
    expect(failed({ failed: 'worker', ready: ['web'] })).toMatchObject({ web: 'runs', worker: 'failed' })
    expect(failed({ failed: 'web', ready: [] })).toMatchObject({ web: 'failed', worker: 'stopped' })
    expect(failed({ failed: 'web', rolled_back: true })).toMatchObject({ worker: 'unchanged: the release before runs' })
    // a deployment from before the API said who it was: nothing is claimed
    expect(failed({ running: 1 })).toMatchObject({ web: 'none', worker: 'none' })
  })

  it('says which part was refused, and that the others were not made', () => {
    const output = { finished: [ADDRESSES[0]], refused: [ADDRESSES[4]] }
    expect(news({ APPLY: ['FAILED', output] }, 'FAILED')).toEqual({
      cdn: 'made',
      web: 'stopped',
      worker: 'stopped',
      db: 'failed',
      registry: 'none'
    })
  })

  it('claims nothing about a deployment from before parts were reported', () => {
    expect(news({ APPLY: ['FAILED', { log_tail: [], resources_created: 3 }] }, 'FAILED')).toEqual({
      cdn: 'none',
      web: 'none',
      worker: 'none',
      db: 'none',
      registry: 'none'
    })
    expect(news({ APPLY: ['SUCCESS'], ROLLOUT: ['SUCCESS'] }, 'SUCCESS')).toMatchObject({ cdn: 'made', web: 'runs' })
  })

  it('an application that does not answer is told at its entrance', () => {
    expect(news({ APPLY: ['SUCCESS'], ROLLOUT: ['SUCCESS'], HEALTH_CHECK: ['FAILED'] }, 'FAILED')).toMatchObject({
      cdn: 'failed: does not answer',
      web: 'runs'
    })
  })
})

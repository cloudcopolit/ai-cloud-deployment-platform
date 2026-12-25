import { describe, expect, it } from 'vitest'

import { resultFromResponse, type ApiFailure } from '@/lib/api/result'
import { DeploymentSummarySchema, type DeploymentSummary } from '@/lib/api/schemas'
import {
  filterDeployments,
  hasReason,
  knownValues,
  looksSecret,
  parseCidrs,
  parseDotEnv,
  rollbackCandidates,
  shortDigest,
  shortId
} from './helpers'
import { memoryFor, serviceChanges, sizeText } from './sizes'
import { DEPLOYMENT_STATUS, deploymentStatus } from './status'
import { containersOf, serversOf, stepSummary, visibleSteps } from './steps'

function deployment(overrides: Partial<DeploymentSummary> = {}): DeploymentSummary {
  return DeploymentSummarySchema.parse({
    id: 'a1b2c3d4-1111-1111-1111-111111111111',
    project_id: 'p',
    environment: { id: 'dev', name: 'dev', size: 'development' },
    status: 'SUCCESS',
    terminal: true,
    kind: 'release',
    commit_sha: 'c'.repeat(40),
    created_at: '2026-12-08T10:00:00Z',
    completed_at: null,
    requested_by: { kind: 'person', name: 'Mariam Adel', token: null, you: false },
    monthly_cost_usd: 31.5,
    error_code: null,
    error_message: null,
    ...overrides
  })
}

const at = (hour: number) => `2026-12-08T${String(hour).padStart(2, '0')}:00:00Z`

describe('deployment lists', () => {
  it('shortens ids and digests', () => {
    expect(shortId(deployment().id)).toBe('a1b2c3d4')
    expect(shortDigest(`x/y@sha256:${'a'.repeat(64)}`)).toBe('sha256:aaaaaaaaaaaa…')
    expect(shortDigest(null)).toBe('—')
    expect(shortDigest('x/y:tag')).toBe('x/y:tag')
  })

  it('filters by environment and by failure', () => {
    const prod = deployment({ environment: { id: 'prod', name: 'prod', size: 'production' }, status: 'BLOCKED' })
    const all = [deployment(), prod]
    expect(filterDeployments(all, 'all')).toHaveLength(2)
    expect(filterDeployments(all, 'dev')).toEqual([all[0]])
    expect(filterDeployments(all, 'failed')).toEqual([prod])
  })

  it('offers earlier successes since the last destroy, newest first', () => {
    const list = [
      deployment({ id: 'before', created_at: at(1) }),
      deployment({ id: 'destroyed', created_at: at(2), status: 'DESTROYED' }),
      deployment({ id: 'first', created_at: at(3) }),
      deployment({ id: 'failed', created_at: at(4), status: 'FAILED' }),
      deployment({ id: 'second', created_at: at(5) }),
      deployment({ id: 'live', created_at: at(6) }),
      deployment({ id: 'other', created_at: at(7), environment: { id: 'x', name: 'x', size: 'staging' } })
    ]
    const offered = rollbackCandidates(list, { id: 'dev', live_deployment_id: 'live' })
    expect(offered.map((d) => d.id)).toEqual(['second', 'first'])
  })
})

describe('reasons of a refusal', () => {
  it('reads machine-readable reasons from the error envelope', () => {
    const body = {
      error: {
        code: 'BAD_REQUEST',
        message: 'Add your IP.',
        details: [{ code: 'NO_ALLOWED_ADDRESSES', message: 'Add your IP.' }]
      }
    }
    const failure = resultFromResponse(400, body, DeploymentSummarySchema) as ApiFailure
    expect(hasReason(failure, 'NO_ALLOWED_ADDRESSES')).toBe(true)
    expect(hasReason(failure, 'MISSING_VARIABLES')).toBe(false)
    expect(hasReason(null, 'MISSING_VARIABLES')).toBe(false)
  })

  it('ignores details of another shape', () => {
    const body = { error: { code: 'CONFLICT', message: 'x', details: { deployment_id: '1' } } }
    expect(resultFromResponse(409, body, DeploymentSummarySchema)).not.toHaveProperty('details')
  })
})

describe('what people type', () => {
  it('turns single addresses into ranges', () => {
    expect(parseCidrs(' 203.0.113.7, 198.51.100.0/24 ')).toEqual(['203.0.113.7/32', '198.51.100.0/24'])
    expect(parseCidrs('')).toEqual([])
  })

  it('reads a .env file and suggests which values are secret', () => {
    const text = `
# comment
export LOG_LEVEL=info   # inline
JWT_SECRET="with spaces # kept"
NEXT_PUBLIC_API_KEY=public
EMPTY=
DATABASE_URL='postgres://u:p@h/db'
LOG_LEVEL=debug
not a line`
    expect(parseDotEnv(text)).toEqual([
      { name: 'LOG_LEVEL', value: 'debug', secret: false },
      { name: 'JWT_SECRET', value: 'with spaces # kept', secret: true },
      { name: 'NEXT_PUBLIC_API_KEY', value: 'public', secret: false },
      { name: 'EMPTY', value: '', secret: false },
      { name: 'DATABASE_URL', value: 'postgres://u:p@h/db', secret: true }
    ])
  })

  it.each(['STRIPE_API_KEY', 'smtp_password', 'GITHUB_TOKEN', 'SENTRY_DSN', 'MONGODB_URI'])('%s is a secret', (name) => {
    expect(looksSecret(name)).toBe(true)
  })

  it.each(['NODE_ENV', 'VITE_TOKEN_NAME', 'KEYBOARD', 'PORT'])('%s is not', (name) => {
    expect(looksSecret(name)).toBe(false)
  })

  it('keeps memory within what the processor allows', () => {
    expect(memoryFor(256, 1024)).toBe(1024)
    expect(memoryFor(1024, 512)).toBe(2048)
    expect(memoryFor(256, 8192)).toBe(2048)
  })
})

describe('status copy', () => {
  it('has a sentence for every status', () => {
    for (const { label, sentence } of Object.values(DEPLOYMENT_STATUS)) {
      expect(label).not.toBe('')
      expect(sentence).toMatch(/\.$/)
    }
    expect(deploymentStatus('NEW_ONE').label).toBe('NEW_ONE')
  })

  it('shows destroy steps only when somebody destroys', () => {
    const steps = [
      { step_type: 'APPLY', status: 'SUCCESS' },
      { step_type: 'DESTROY', status: 'QUEUED' },
      { step_type: 'VERIFY_CLEAN', status: 'QUEUED' }
    ]
    expect(visibleSteps(steps)).toHaveLength(1)
    expect(visibleSteps(steps.map((s) => (s.step_type === 'DESTROY' ? { ...s, status: 'RUNNING' } : s)))).toHaveLength(3)
  })
})

describe('services of one environment', () => {
  const small = { cpu: 256, memory: 512, min_tasks: 1, max_tasks: 1 }

  it('says a size in words', () => {
    expect(sizeText(small)).toBe('0.25 vCPU, 0.5 GB, 1 copy')
    expect(sizeText({ ...small, cpu: 1024, memory: 2048, min_tasks: 2, max_tasks: 6 })).toBe('1 vCPU, 2 GB, 2 to 6 copies')
  })

  it('names an own size that was given up, so the API forgets it', () => {
    expect(serviceChanges({ api: small, worker: small }, { api: small })).toEqual({ api: small, worker: null })
    expect(serviceChanges({}, { api: small })).toEqual({ api: small })
  })
})

it('fills in what it knows, and makes up what nobody has to know', () => {
  const suggested = {
    DB: { kind: 'plain', value: '{{DB_HOST}}' },
    KEY: { kind: 'secret', value: null },
    LATER: { kind: 'plain', value: '{{APP_URL}}' }
  } as const
  expect(knownValues({ missing: ['DB', 'KEY', 'OTHER'], suggested })).toEqual([
    { name: 'DB', kind: 'plain', value: '{{DB_HOST}}' },
    { name: 'KEY', kind: 'secret', generate: true }
  ])
})

describe('what a step produced', () => {
  const build = (status: string, output_data: Record<string, unknown>) => stepSummary({ step_type: 'BUILD', status, output_data })

  it('follows every build of a release', () => {
    expect(build('RUNNING', { phase: 'PRE_BUILD', services: { api: 'PRE_BUILD' } })).toBe('pre build')
    expect(build('RUNNING', { phase: 'BUILD', services: { api: 'BUILD', web: 'COMPLETED' } })).toBe('api: build, web: completed')
    expect(build('SUCCESS', { built: ['web'], reused: ['api'] })).toBe('web, api (built before)')
    expect(build('SUCCESS', { built: [], reused: ['api'] })).toBe('this version was built before')
    expect(build('SUCCESS', { built: ['api'], reused: [] })).toBeNull()
  })

  it('says how far a change is and what it waits for', () => {
    const apply = (output_data: Record<string, unknown>) => stepSummary({ step_type: 'APPLY', status: 'RUNNING', output_data })
    const working_on = ['module.edge.aws_cloudfront_vpc_origin.this["api"]', 'module.services[0].aws_iam_role.task']
    expect(apply({ done: 12, of: 30, working_on })).toBe(
      '12 of 30 done, working on: Way from CloudFront to the services api, Role'
    )
    expect(apply({ done: 0, of: null, working_on: [] })).toBe('0 done')
  })

  it('says why a step has nothing to show', () => {
    const many = {
      step_type: 'ROLLOUT',
      status: 'RUNNING',
      output_data: { ready: ['db-setup'], starting: ['kafka'], waiting: ['api'] }
    }
    expect(stepSummary(many)).toBe('1 of 3 ready')
    expect(containersOf(many).map((one) => [one.name, one.status])).toEqual([
      ['kafka', 'RUNNING'],
      ['api', 'QUEUED'],
      ['db-setup', 'SUCCESS']
    ])
    const again = { ready: ['db'], starting: ['pay'], waiting: [], trying_again: { pay: 2 } }
    expect(containersOf({ step_type: 'ROLLOUT', output_data: again })[0]?.note).toContain('ended 2 times')
    expect(containersOf({ step_type: 'ROLLOUT', output_data: { ready: [], starting: ['web'], waiting: [] } })).toEqual([])
    expect(stepSummary({ step_type: 'ROLLOUT', status: 'SKIPPED', output_data: null })).toBe('not needed')
    expect(stepSummary({ step_type: 'ROLLOUT', status: 'SUCCESS', output_data: { running: 3 } })).toBe('3 running')
  })
})

it('shows what each of several servers said', () => {
  const servers = { 'web-2': { status: 'RUNNING', note: 'Fetches the image of web' }, 'web-3': { status: 'SUCCESS' } }
  expect(serversOf({ output_data: { servers } })).toEqual([
    { name: 'web-2', status: 'RUNNING', note: 'Fetches the image of web' },
    { name: 'web-3', status: 'SUCCESS', note: undefined }
  ])
  expect(serversOf({ output_data: null })).toEqual([])
})

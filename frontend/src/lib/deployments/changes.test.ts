import { readFileSync } from 'node:fs'
import { describe, expect, it } from 'vitest'

import { DESCRIBED_TYPES, countChanges, groupChanges, planSentence } from './changes'

const one = (type: string, action: string, address = `module.x[0].${type}.this`) => ({ address, type, action })

describe('a plan, in the order a person should read it', () => {
  it('puts lost data before an outage, and both before everything else', () => {
    const { dangerous, changed, added } = groupChanges(
      [
        one('aws_ecs_cluster', 'create'),
        one('aws_ecs_service', 'delete', 'module.services[0].aws_ecs_service.this["worker"]'),
        one('aws_lb', 'update'),
        one('aws_elasticache_replication_group', 'replace')
      ],
      'private'
    )
    expect(dangerous.map((c) => [c.title, c.name, c.action, c.loss?.impact])).toEqual([
      ['Cache', null, 'replace', 'data'],
      ['Service', 'worker', 'delete', 'outage']
    ])
    expect([changed.length, added.length]).toEqual([1, 1])
  })

  it('does not raise an alarm about what every release does', () => {
    const changes = groupChanges([one('aws_ecs_task_definition', 'replace')], 'public')
    expect(changes.dangerous).toEqual([])
    expect(changes.routine).toHaveLength(1)
    expect(countChanges(changes).replaced).toBe(1)
    expect(planSentence(changes)).toBe('Only the version of the application changes.')
  })

  it('shows what the internet can reach, and only when the environment is public', () => {
    const plan = [one('aws_cloudfront_distribution', 'create')]
    expect(groupChanges(plan, 'public').exposed).toHaveLength(1)
    expect(groupChanges(plan, 'private').exposed).toHaveLength(0)
  })

  it('treats a type nobody described as serious', () => {
    expect(groupChanges([one('aws_new_thing', 'delete')], 'private').dangerous).toHaveLength(1)
  })

  it('counts every resource exactly once', () => {
    const plan = ['delete', 'replace', 'update', 'create'].flatMap((action) =>
      [...DESCRIBED_TYPES].map((type) => one(type, action))
    )
    const { removed, replaced, changed, added } = countChanges(groupChanges(plan, 'public'))
    expect(removed + replaced + changed + added).toBe(plan.length)
  })

  it('knows every type the rules allow in a plan', () => {
    const rules = readFileSync('../backend/app/deploy/policy.py', 'utf8')
    const allowed = /ALLOWED_TYPES = frozenset\(\s*\{([^}]*)\}/.exec(rules)?.[1] ?? ''
    const types = [...allowed.matchAll(/"(\w+)"/g)].map((match) => match[1] ?? '')
    expect(types.length).toBeGreaterThan(30)
    expect(types.filter((type) => !DESCRIBED_TYPES.has(type))).toEqual([])
  })

  it.each([
    [[one('aws_elasticache_replication_group', 'delete')], 'This plan deletes data in 1 place. Read that first.'],
    [[one('aws_ecs_service', 'delete')], 'This plan removes 1 resource. No stored data is deleted.'],
    [[one('aws_lb', 'create')], 'Nothing is removed and no stored data is deleted.']
  ])('says it in one sentence', (plan, sentence) => {
    expect(planSentence(groupChanges(plan, 'private'))).toBe(sentence)
  })
})

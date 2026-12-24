import { describe, expect, it } from 'vitest'

import type { PlanComponent } from '@/lib/api/schemas'
import { describe as describeNode } from './catalog'
import { callsOf, columnsOf, linksOf } from './service-map-layout'

const box = (id: string, config: Record<string, unknown>, depends_on: string[] = []): PlanComponent =>
  ({ id, type: 'ecs_service', depends_on, config, rationale: 'because' }) as PlanComponent

const SHOP: PlanComponent[] = [
  { id: 'vpc', type: 'vpc', depends_on: [], config: {}, rationale: 'network' },
  { id: 'db', type: 'rds', depends_on: ['vpc'], config: {}, rationale: 'data' },
  box('web', { role: 'service', path: '/', calls: ['orders'] }),
  box('orders', { role: 'service', path: null, calls: ['stock', 'kafka'] }, ['db', 'secrets', 'kafka']),
  box('stock', { role: 'service', path: null, calls: ['orders'] }, ['db']),
  box('mailer', { role: 'worker', path: null, calls: ['kafka'] }),
  box('kafka', { role: 'store', path: null }),
  box('db-setup', { role: 'job', path: null }, ['db'])
]

describe('the map of an application of many containers', () => {
  it('goes from the visitors to the data', () => {
    expect(columnsOf(SHOP).map((c) => [c.title, c.items.map((i) => i.id)])).toEqual([
      ['Open to visitors', ['web']],
      ['Called by them', ['orders']],
      ['Further inside', ['stock']],
      ['On their own', ['mailer', 'db-setup']],
      ['Data', ['kafka', 'db']]
    ])
  })

  it('links a container to whom it calls and to the data it uses, and to nothing that everybody has', () => {
    expect(callsOf(SHOP[3]!, SHOP)).toEqual(['stock', 'kafka', 'db'])
    expect(linksOf(SHOP)).not.toContainEqual(expect.objectContaining({ to: 'secrets' }))
  })

  it('says what a container is there for', () => {
    expect(SHOP.slice(5).map((c) => describeNode(c).label)).toEqual([
      'Background worker',
      'Data in a container',
      'Runs before a release'
    ])
  })
})

import { describe, expect, it } from 'vitest'

import type { ArchitecturePlan, PlanComponent } from '@/lib/api/schemas'
import type { Part, Shape } from '@/components/board/shape'
import { ENGLISH } from '@/lib/text/say'
import { shapesOf, type PartData } from './shape'

const part = (id: string, type: string, depends_on: string[] = [], config = {}) =>
  ({ id, type, depends_on, config, rationale: '' }) as PlanComponent
const planOf = (components: PlanComponent[]) => ({ region: 'eu-west-1', components }) as unknown as ArchitecturePlan

const SMALL = planOf([
  part('vpc', 'vpc'),
  part('cdn', 'cloudfront'),
  part('balancer', 'alb', ['cdn', 'vpc']),
  part('web', 'ecs_service', ['balancer', 'registry']),
  part('db', 'rds', ['vpc']),
  part('registry', 'ecr'),
  part('logs', 'cloudwatch')
])
const LARGE = planOf([
  part('vpc', 'vpc'),
  part('cdn', 'cloudfront'),
  ...Array.from({ length: 30 }, (_, i) =>
    part(`s${i}`, 'ecs_service', ['db'], { role: 'service', path: i ? null : '/', calls: i ? [] : ['s1', 's2'] })
  ),
  part('db', 'rds', ['vpc'])
])

const overlaps = (a: Part<PartData>, b: Part<PartData>) =>
  a.x < b.x + b.width && b.x < a.x + a.width && a.y < b.y + b.height && b.y < a.y + a.height
const inside = (one: { x: number; y: number; width: number; height: number }, shape: Shape<PartData>) =>
  one.x >= 0 && one.y >= 0 && one.x + one.width <= shape.width + 0.5 && one.y + one.height <= shape.height + 0.5

describe('where the parts of a design stand', () => {
  it.each([
    ['a small one', SMALL],
    ['a large one', LARGE],
    ['only a site', planOf([part('cdn', 'cloudfront'), part('files', 's3', ['cdn'])])]
  ])('%s has room for every part, in a wide place and in a narrow one', (_, plan) => {
    const shown = plan.components.filter((c) => c.type !== 'vpc').length + 1
    for (const shape of Object.values(shapesOf(plan))) {
      expect(shape.parts).toHaveLength(shown)
      shape.parts.forEach((a, i) =>
        shape.parts.slice(i + 1).forEach((b) => expect(overlaps(a, b), `${a.id} on ${b.id}`).toBe(false))
      )
      expect([...shape.parts, ...shape.frames].filter((one) => !inside(one, shape))).toEqual([])
    }
  })

  it('goes from the visitors to the data', () => {
    const x = Object.fromEntries(shapesOf(SMALL).wide.parts.map((one) => [one.id, one.x]))
    expect([x.users, x.cdn, x.balancer, x.web, x.db]).toEqual(
      [x.users, x.cdn, x.balancer, x.web, x.db].toSorted((a, b) => a! - b!)
    )
  })

  it('names a container by its name and a service of AWS by what it is', () => {
    const name = Object.fromEntries(shapesOf(SMALL).wide.parts.map(({ id, data }) => [id, [data.name, data.under]]))
    expect([name.web, name.db]).toEqual([
      ['web', 'ECS on Fargate'],
      ['RDS', 'db']
    ])
  })

  it('shows only what is placed while it is put together', () => {
    const reveal = { nodes: new Set(['users', 'cdn']), links: new Set(['users->cdn']), frame: false, fresh: 'cdn' }
    const { wide } = shapesOf(SMALL, ENGLISH, reveal)
    expect(wide.parts.filter(({ data }) => !data.hidden).map(({ id }) => id)).toEqual(['users', 'cdn'])
    expect(wide.links.filter(({ hidden }) => !hidden).map(({ to }) => to)).toEqual(['cdn'])
  })
})

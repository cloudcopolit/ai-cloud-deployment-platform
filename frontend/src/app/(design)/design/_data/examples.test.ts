import { describe, expect, it } from 'vitest'

import { countChanges, groupChanges } from '@/lib/deployments/changes'
import { logs, plan } from './examples'

describe('the examples of the component book', () => {
  it('pass the schemas the application checks real answers with', () => {
    // parsing happens when the module is loaded; an example that does not fit fails right there
    expect(logs.length).toBeGreaterThan(0)
    expect(plan.requested_by.name).toBe('Mariam Adel')
  })
  it('hold a plan with something of everything', () => {
    const changes = groupChanges(plan.plan_summary?.resources ?? [], plan.access)
    expect(countChanges(changes)).toEqual({ removed: 1, replaced: 2, changed: 3, added: 4, exposed: 1 })
    expect(changes.dangerous.map((change) => change.title)).toEqual(['Cache', 'Service'])
    expect(plan.cost_estimate?.lines.reduce((sum, line) => sum + line.monthly_usd, 0)).toBeCloseTo(
      plan.cost_estimate?.monthly_total ?? 0
    )
  })
})

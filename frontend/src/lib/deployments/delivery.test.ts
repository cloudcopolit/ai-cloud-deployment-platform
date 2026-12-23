import { describe, expect, it } from 'vitest'

import { checkNames, deliveryStatus } from './delivery'

describe('the way of a commit', () => {
  it('is told by its deployment while there is one', () => {
    expect(deliveryStatus({ status: 'DEPLOYING', deployment_status: 'AWAITING_APPROVAL' }).label).toBe('Waiting for approval')
    expect(deliveryStatus({ status: 'BLOCKED', deployment_status: null })).toEqual({ label: 'Needs you', tone: 'warn' })
    expect(deliveryStatus({ status: 'SOMETHING_NEW', deployment_status: null }).label).toBe('something_new')
  })

  it('reads names of checks as a person types them', () => {
    expect(checkNames(' tests, lint,,tests ')).toEqual(['tests', 'lint'])
    expect(checkNames('')).toEqual([])
  })
})

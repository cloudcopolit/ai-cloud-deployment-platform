import { describe, expect, it } from 'vitest'

import { actionText, detailText } from './audit'

describe('audit entries in words', () => {
  it('names an action', () => {
    expect(actionText('DEPLOYMENT_APPROVED')).toBe('Deployment approved')
    expect(actionText('API_TOKEN_CREATED')).toBe('API token created')
    expect(actionText('AWS_ACCOUNT_CONNECTED')).toBe('AWS account connected')
  })

  it('shows details in one line and leaves out what is empty', () => {
    const details = { environment: 'dev', images: [], source_deployment_id: null, changed: { approval: 'always' }, days: 90 }
    expect(detailText(details)).toBe('environment: dev · changed: approval: always · days: 90')
    expect(detailText({})).toBe('')
  })
})

import { describe, expect, it } from 'vitest'

import type { AwsAccount, Server } from '@/lib/api/schemas'
import { firstPlace, isServer, placeFields, placeOf } from './places'

describe('where an environment runs', () => {
  it('turns into one value and back', () => {
    for (const place of [
      { aws_account_id: 'a1', server_id: null },
      { aws_account_id: null, server_id: 's1' },
      { aws_account_id: null, server_id: null }
    ]) {
      const { aws_account_id = null, server_id = null } = placeFields(placeOf(place))
      expect({ aws_account_id, server_id }).toEqual(place)
    }
    expect(isServer('server:s1')).toBe(true)
    expect(isServer('aws:a1')).toBe(false)
  })

  it('starts with an account, then a server, then nothing', () => {
    const accounts = [{ id: 'a1' }] as AwsAccount[]
    const servers = [{ id: 's1' }] as Server[]
    expect(firstPlace({ accounts, servers })).toBe('aws:a1')
    expect(firstPlace({ accounts: [], servers })).toBe('server:s1')
    expect(firstPlace({ accounts: [], servers: [] })).toBe('')
  })
})

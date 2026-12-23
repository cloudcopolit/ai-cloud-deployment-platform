import { describe, expect, it } from 'vitest'
import { z } from 'zod'

import { dataOf, OFFLINE, resultFromResponse } from './result'

describe('what came with an answer', () => {
  it('tells an empty answer from a failure', () => {
    // a colleague was removed, a client taken off the list: there is nothing more to say
    expect(dataOf(resultFromResponse(204, null, z.unknown()))).toEqual({})
    expect(dataOf(resultFromResponse(409, { error: { code: 'CONFLICT', message: 'No.' } }, z.unknown()))).toBeNull()
    expect(dataOf(OFFLINE)).toBeNull()
  })

  it('keeps what there is', () => {
    expect(dataOf(resultFromResponse(200, { id: 'a' }, z.object({ id: z.string() })))).toEqual({ id: 'a' })
  })
})

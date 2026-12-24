import { expect, test } from 'vitest'

import { addressList, environmentName, pinnedImage, portList, portsOf } from './rules'

const said = (rule: { safeParse: (value: string) => { error?: { issues: { message: string }[] } } }, value: string) =>
  rule.safeParse(value).error?.issues[0]?.message

test('addresses are IPv4 and may be ranges', () => {
  expect(said(addressList, '')).toBeUndefined()
  expect(said(addressList, '203.0.113.7, 198.51.100.0/24\n10.0.0.1')).toBeUndefined()
  for (const wrong of ['203.0.113', '256.0.0.1', '10.0.0.0/33', 'localhost'])
    expect(said(addressList, `10.0.0.1, ${wrong}`)).toContain(wrong)
})

test('ports are ports', () => {
  expect(said(portList, '587 5432')).toBeUndefined()
  expect(said(portList, '0')).toContain('0 is not a port')
  expect(said(portList, '587, 70000')).toContain('70000')
  expect(portsOf('587, 5432')).toEqual([587, 5432])
})

test('a name nobody has, in the letters an address can hold', () => {
  const rule = environmentName(['dev', 'live'], 'dev')
  expect(said(rule, '')).toContain('dev already')
  expect(said(environmentName([], 'dev'), '')).toBeUndefined()
  expect(said(rule, 'live')).toContain('live already')
  expect(said(rule, 'test-2')).toBeUndefined()
  for (const wrong of ['T1', 'a', '2nd', 'end-', 'x'.repeat(21)]) expect(said(rule, wrong)).toContain('2 to 20')
})

test('an image is pinned by its digest', () => {
  expect(said(pinnedImage, '')).toBeUndefined()
  expect(said(pinnedImage, `1.dkr.ecr.eu-west-1.amazonaws.com/app@sha256:${'a'.repeat(64)}`)).toBeUndefined()
  expect(said(pinnedImage, 'app:latest')).toContain('@sha256:')
})

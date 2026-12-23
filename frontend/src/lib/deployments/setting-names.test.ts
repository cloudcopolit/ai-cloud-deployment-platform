import { expect, it } from 'vitest'

import type { EnvironmentSettings } from '@/lib/api/schemas'
import { changedNames, settingName } from './setting-names'

const settings = { cpu: 256, memory: 512, access: 'private', database: { backup_days: 7 } } as EnvironmentSettings

it('names what differs, in words', () => {
  expect(changedNames(settings, { ...settings, cpu: 512, access: 'public' })).toEqual(['processor', 'who can open it'])
  expect(changedNames(settings, { ...settings })).toEqual([])
})

it('knows parts of a setting, and stays readable for new ones', () => {
  expect(settingName('database.multi_az')).toBe('database')
  expect(settingName('brand_new.thing')).toBe('brand new thing')
})

import { expect, it } from 'vitest'

import type { PreviewRule } from '@/lib/api/schemas'
import { changedParts, PREVIEW_NAMES, usualDays, workflowStep } from './previews'

const rule: PreviewRule = {
  on: false,
  branch: null,
  label: null,
  most: 3,
  days: 3,
  monthly_budget_usd: 80,
  with_secrets: false
}

it('names what differs', () => {
  expect(changedParts(PREVIEW_NAMES, rule, rule)).toEqual([])
  expect(changedParts(PREVIEW_NAMES, rule, { ...rule, on: true, days: 5 })).toEqual(['copies for pull requests', 'how long'])
})

it('writes a step that asks for no key', () => {
  const step = workflowStep('shop/production', 'https://api.example.com')
  expect(step).toContain('id-token: write')
  expect(step).toContain('environment: shop/production')
  expect(step).not.toMatch(/token:\s*\$/)
})

it('starts from the week people have', () => {
  expect(usualDays('Africa/Cairo')).toEqual([1, 2, 3, 4, 7])
  expect(usualDays('Europe/Berlin')).toEqual([1, 2, 3, 4, 5])
})

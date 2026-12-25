import { expect, test } from 'vitest'

import { EXAMPLE, minutes, RUNS, seconds } from './measured'

test('the example at the top is the run in the table of times', () => {
  const run = RUNS.find((r) => r.id === 'three')!
  const [build, plan, create, database, start] = EXAMPLE.steps.map((step) => step.seconds)
  expect([build + plan, create, database + start]).toEqual([run.buildAndPlan, run.create, run.start])
  expect(EXAMPLE.usd).toBe(run.usd)
})

test('minutes read like a clock', () => {
  expect(RUNS.map(seconds).map(minutes)).toEqual(['4:33', '18:03', '17:45'])
})

import { spawn, type ChildProcess } from 'node:child_process'
import { expect, test } from '@playwright/test'

import { API, expectAccessible, field, openRepository, signInAsNew } from './helpers'

/* An environment on a server, with the real agent and a real Docker on this machine. It needs the
 * program (E2E_AGENT, built from go/) and root, so it runs where scripts/e2e.sh provides both. */
const AGENT = process.env.E2E_AGENT
const running: ChildProcess[] = []

test.skip(!AGENT, 'E2E_AGENT names no agent')
test.setTimeout(600_000)
test.afterAll(() => running.forEach((agent) => agent.kill('SIGTERM')))

test('from an install command to an application on a server, and away again', async ({ page }) => {
  // a team of its own: a free one has a single environment, and the walks before this use theirs
  await signInAsNew(page, 'Samir Adel')
  await page.getByRole('navigation', { name: 'Main' }).getByRole('link', { name: 'Servers' }).first().click()
  await field(page, 'Name').fill('this machine')
  await page.getByRole('button', { name: 'Add server' }).click()
  const command = (await page.getByLabel('Install command').textContent()) ?? ''
  const key = /cps_[\w-]{43}/.exec(command)?.[0] ?? ''
  expect(key).not.toBe('')
  await expect(page.getByText('Waiting for the command')).toBeVisible()
  await expectAccessible(page, 'servers')

  running.push(
    spawn('sudo', ['-n', 'env', `PATH=${process.env.PATH}`, 'sh', '../e2e/agent.sh', AGENT ?? '', API, key], { stdio: 'inherit' })
  )
  await expect(page.getByText('Online').first()).toBeVisible({ timeout: 60_000 })
  await expect(page.getByText(/CPUs?, .* GB memory/).first()).toBeVisible()
  await expect(page.getByLabel('Install command')).toHaveCount(0) // it is used up

  // its code
  await page.goto('/dashboard')
  await page.getByRole('button', { name: 'New project' }).click()
  await page.getByLabel('Project name').fill('Box Shop')
  await page.getByRole('button', { name: 'Create project' }).click()
  await expect(page.getByRole('heading', { name: 'Box Shop', level: 1 })).toBeVisible()
  await openRepository(page, 'e2e/hello-server')
  await page.getByRole('button', { name: 'Analyze this commit' }).click()
  await page.getByRole('button', { name: 'Propose a design' }).click({ timeout: 60_000 })
  await page.getByRole('link', { name: 'Deploy this design' }).click()

  // an environment on that server, open to everybody
  const create = page.getByRole('button', { name: 'New environment' })
  await expect(create.or(page.getByLabel('Runs on'))).toBeVisible()
  if (await create.isVisible()) await create.click()
  await field(page, 'Name').fill('box')
  const here = field(page, 'Runs on').locator('option', { hasText: 'this machine' })
  await field(page, 'Runs on').selectOption((await here.getAttribute('value')) ?? '')
  await page.getByRole('button', { name: 'Create environment' }).click()
  // leaving before the answer would cancel it
  await expect(page.getByRole('radio', { name: /box/ })).toBeVisible()
  const deployPage = page.url()
  await page.goto('/servers')
  await page
    .getByRole('main')
    .getByRole('link', { name: /Box Shop.*box/ })
    .click()
  await page.getByRole('tab', { name: 'Size and access' }).click()
  await page.getByLabel('Everyone on the internet').check()
  await expect(page.getByText(/^\d+ MB of memory/).first()).toBeVisible()
  await page.getByRole('button', { name: 'Save', exact: true }).click()
  await expect(page.getByText('Saved. The next deployment uses these settings.')).toBeVisible()
  await expectAccessible(page, 'settings of a server')

  // plan, look, approve
  await page.goto(deployPage)
  await page.getByRole('radio', { name: /box/ }).check()
  await page.getByRole('button', { name: 'Build and plan' }).click()
  const decision = page.getByRole('region', { name: 'Release to box?' })
  await expect(decision).toBeVisible({ timeout: 60_000 })
  await expect(page.getByRole('region', { name: /Changed and new/ })).toContainText('Container')
  await expectAccessible(page, 'plan for a server')
  // a plan that breaks a rule cannot be approved: the rules are in the message then
  await expect(decision.getByLabel(/I read the changes/), await page.getByRole('main').innerText()).toBeVisible()
  await decision.getByLabel(/I read the changes/).check()
  await decision.getByRole('button', { name: 'Approve' }).click()
  await page.getByRole('button', { name: 'Deploy to box' }).click()
  await expect(page.getByText('Your application is live')).toBeVisible({ timeout: 300_000 })
  const address = await page
    .getByRole('link', { name: /^http:\/\/[\d.]+:\d+/ })
    .first()
    .getAttribute('href')
  const answer = await fetch(address ?? '')
  expect(await answer.text()).toContain('hello from release one')

  // what it wrote and how it is doing, from the server itself
  await page.goto('/servers')
  await page
    .getByRole('main')
    .getByRole('link', { name: /Box Shop.*box/ })
    .click()
  await page.getByRole('tab', { name: 'Logs' }).click()
  const lines = page.getByRole('region', { name: 'Log lines' })
  await expect(lines).toContainText('Server address', { timeout: 40_000 })
  await page.getByLabel('Lines that contain').fill('nobody writes this')
  await page.getByRole('button', { name: 'Search' }).click()
  await expect(page.getByText('No line contains this')).toBeVisible({ timeout: 40_000 })
  await page.getByLabel('Lines that contain').fill('SERVER ADDRESS')
  await page.getByRole('button', { name: 'Search' }).click()
  await expect(lines).toContainText('Server address', { timeout: 40_000 })
  await expectAccessible(page, 'logs')
  await page.getByRole('tab', { name: 'Metrics' }).click()
  await page.getByLabel('Time').selectOption('Last hour')
  const memory = page.getByRole('slider', { name: 'Memory, The whole server' })
  await expect(memory).toHaveAttribute('aria-valuetext', /^[\d.]+% at \d\d:\d\d$/, { timeout: 90_000 })
  await expectAccessible(page, 'metrics')

  // a pull request gets a copy of its own, without anybody approving it
  await page.getByRole('tab', { name: 'New code' }).click()
  const copies = page.getByRole('region', { name: 'Copies for pull requests' })
  await copies.getByLabel(/Make a copy for each open pull request/).check()
  await copies.getByRole('button', { name: 'Save', exact: true }).click()
  const copy = copies.getByRole('listitem').filter({ hasText: 'pr-7' })
  await expect(copy).toContainText('Greet differently', { timeout: 60_000 })
  await expect(copy).toContainText('Live', { timeout: 300_000 })
  await expectAccessible(page, 'copies for pull requests')
  const there = (await copy.getByRole('link', { name: /^Open/ }).getAttribute('href')) ?? ''
  expect(there).not.toBe(address)
  expect(await (await fetch(there)).text()).toContain('hello from the pull request')
  expect(await (await fetch(address ?? '')).text()).toContain('hello from release one')
  await copies.getByLabel(/Make a copy for each open pull request/).uncheck()
  await copies.getByRole('button', { name: 'Save', exact: true }).click()
  await expect(copy).toHaveCount(0, { timeout: 240_000 })
  await expect(fetch(there)).rejects.toThrow()

  // and nothing is left of it
  await page.getByRole('tab', { name: 'Overview' }).click()
  await page.getByRole('button', { name: /^Destroy/ }).click()
  await page.getByLabel('Type box to go on').fill('box')
  await page.getByRole('button', { name: 'Destroy environment', exact: true }).click()
  await expect(page.getByRole('region', { name: 'Proof that nothing is left' })).toContainText('Nothing is left.', {
    timeout: 120_000
  })
  await expect(fetch(address ?? '')).rejects.toThrow()
})

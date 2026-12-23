import { spawn, type ChildProcess } from 'node:child_process'
import { expect, test } from '@playwright/test'

import { API, expectAccessible, field, openDemoProject, openRepository, signIn } from './helpers'

/* An environment on a server, with the real agent and a real Docker on this machine. It needs the
 * program (E2E_AGENT, built from go/) and root, so it runs where scripts/e2e.sh provides both. */
const AGENT = process.env.E2E_AGENT
const running: ChildProcess[] = []

test.skip(!AGENT, 'E2E_AGENT names no agent')
test.setTimeout(600_000)
test.afterAll(() => running.forEach((agent) => agent.kill('SIGTERM')))

test('from an install command to an application on a server, and away again', async ({ page }) => {
  await signIn(page, 'owner')
  await page.getByRole('navigation', { name: 'Main' }).getByRole('link', { name: 'Servers' }).first().click()
  await field(page, 'Name').fill('this machine')
  await page.getByRole('button', { name: 'Add server' }).click()
  const command = (await page.getByLabel('Install command').textContent()) ?? ''
  const key = /cps_[\w-]{43}/.exec(command)?.[0] ?? ''
  expect(key).not.toBe('')
  await expect(page.getByText('Waiting for the command')).toBeVisible()
  await expectAccessible(page, 'servers')

  running.push(spawn('sudo', ['-n', 'env', `PATH=${process.env.PATH}`, 'sh', '../e2e/agent.sh', AGENT ?? '', API, key], { stdio: 'inherit' }))
  await expect(page.getByText('Online')).toBeVisible({ timeout: 60_000 })
  await expect(page.getByText(/CPUs?, .* GB memory/)).toBeVisible()
  await expect(page.getByLabel('Install command')).toHaveCount(0) // it is used up

  // its code
  await page.goto('/dashboard')
  await openDemoProject(page)
  await openRepository(page, 'e2e/hello-server')
  await page.getByRole('button', { name: 'Analyze this commit' }).click()
  await page.getByRole('button', { name: /Propose (an )?architecture/ }).click({ timeout: 60_000 })
  await page.getByRole('link', { name: /Deploy/ }).first().click()

  // an environment on that server, open to everybody
  const create = page.getByRole('button', { name: 'New environment' })
  await expect(create.or(page.getByLabel('Runs on'))).toBeVisible()
  if (await create.isVisible()) await create.click()
  await field(page, 'Name').fill('box')
  const here = field(page, 'Runs on').locator('option', { hasText: 'this machine' })
  await field(page, 'Runs on').selectOption((await here.getAttribute('value')) ?? '')
  await page.getByRole('button', { name: 'Create environment' }).click()
  const deployPage = page.url()
  await page.goto('/servers')
  await page.getByRole('link', { name: 'Demo Shop / box' }).click()
  await page.getByRole('tab', { name: 'Size and access' }).click()
  await page.getByLabel('Everyone on the internet').check()
  await expect(page.getByText(/^\d+ MB of memory at most$/)).toBeVisible()
  await page.getByRole('button', { name: 'Save settings' }).click()
  await expect(page.getByRole('button', { name: 'Save settings' })).toBeEnabled()
  await expectAccessible(page, 'settings of a server')

  // plan, look, approve
  await page.goto(deployPage)
  await page.getByRole('radio', { name: /box/ }).check()
  await page.getByRole('button', { name: 'Build and plan' }).click()
  await expect(page.getByRole('heading', { name: 'What changes on this machine' })).toBeVisible({ timeout: 60_000 })
  await expect(page.getByText('Container app').or(page.getByText(/Container /)).first()).toBeVisible()
  await expectAccessible(page, 'plan for a server')
  // a plan that breaks a rule cannot be approved: the rules are in the message then
  await expect(page.getByLabel(/I looked at the changes/), await page.getByRole('main').innerText()).toBeVisible()
  await page.getByLabel(/I looked at the changes/).check()
  await page.getByRole('button', { name: 'Approve' }).click()
  await page.getByRole('button', { name: 'Deploy to box' }).click()
  await expect(page.getByText('Deployed, and the application answers.')).toBeVisible({ timeout: 300_000 })
  const address = await page.getByRole('link', { name: /^http:\/\/[\d.]+:\d+/ }).first().getAttribute('href')
  const answer = await fetch(address ?? '')
  expect(await answer.text()).toContain('hello from release one')

  // what it wrote and how it is doing, from the server itself
  await page.goto('/servers')
  await page.getByRole('link', { name: 'Demo Shop / box' }).click()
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

  // and nothing is left of it
  await page.getByRole('tab', { name: 'Overview' }).click()
  await page.getByLabel(/to confirm/).fill('box')
  await page.getByRole('button', { name: 'Destroy' }).click()
  await expect(page.getByText('Nothing is left.', { exact: true })).toBeVisible({ timeout: 120_000 })
  await expect(fetch(address ?? '')).rejects.toThrow()
})

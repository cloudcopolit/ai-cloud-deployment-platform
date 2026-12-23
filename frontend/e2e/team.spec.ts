import { expect, test, type Page } from '@playwright/test'

import { expectAccessible, field, signIn } from './helpers'

async function invite(page: Page, person: string, role: string) {
  await field(page, 'Email address or GitHub login').fill(person)
  await field(page, 'Role').selectOption({ label: role })
  await page.getByRole('button', { name: 'Make the link' }).click()
}

test.describe.configure({ mode: 'serial' })

test('invite somebody, make an exception, create a token, and find all of it in the audit log', async ({ page, browser }) => {
  await signIn(page, 'admin')
  await page.getByRole('navigation', { name: 'Main' }).getByRole('link', { name: 'Members and access' }).first().click()
  await expect(page.getByText('Your role: Admin.')).toBeVisible()
  await expectAccessible(page, 'members')
  // an admin does not touch owners
  await expect(page.getByLabel('Role of Alice Owner')).toHaveCount(0)

  // three people is all this plan holds: somebody has to leave first
  await invite(page, '@carol-developer', 'Approver')
  await expect(page.getByText('Your plan is full')).toBeVisible()
  await page.getByRole('button', { name: 'Remove… Carol Developer' }).click()
  await page.getByRole('alertdialog').getByRole('button', { name: 'Remove', exact: true }).click()
  await expect(page.getByLabel('Role of Carol Developer')).toHaveCount(0)
  await invite(page, '@carol-developer', 'Approver')
  const link = (await page.getByLabel('Invitation link').textContent()) ?? ''
  expect(link).toMatch(/\/invite#cpi_[\w-]{43}$/)
  await expect(page.getByRole('listitem').filter({ hasText: '@carol-developer' })).toContainText('Approver')

  // the link is for Carol, and this is Bob
  const path = link.replace(/^https?:\/\/[^/]+/, '')
  await page.goto(path)
  await expect(page.getByRole('heading', { name: 'Join Acme Startup' })).toBeVisible()
  await expect(page.getByText('You are signed in as somebody else')).toBeVisible()
  expect(page.url()).not.toContain('cpi_')
  await expectAccessible(page, 'invitation')

  // Carol opens it before she signs in, and it waits for her
  const other = await browser.newContext()
  const carol = await other.newPage()
  await carol.goto(path)
  await expect(carol.getByRole('heading', { name: 'You are invited to a team' })).toBeVisible()
  await signIn(carol, 'member')
  await carol.getByRole('link', { name: 'Open it' }).click()
  await carol.getByRole('button', { name: 'Join the team' }).click()
  await expect(carol.getByText('Your role: Approver.')).toBeVisible()
  await expect(carol.getByRole('heading', { name: 'Invite somebody' })).toHaveCount(0)
  await expect(carol.getByRole('button', { name: 'Leave…' })).toBeVisible()
  await other.close()

  await page.goto('/dashboard')
  await page.getByRole('navigation', { name: 'Main' }).getByRole('link', { name: 'Members and access' }).first().click()
  await page.getByLabel('Role of Carol Developer').selectOption({ label: 'Developer' })
  await expect(page.getByLabel('Role of Carol Developer')).toBeEnabled()

  await field(page, 'Person').selectOption({ label: 'Carol Developer' })
  await field(page, 'Role there').selectOption({ label: 'Viewer' })
  await page.getByRole('button', { name: 'Add', exact: true }).click()
  await expect(page.getByText(/is Viewer in Demo Shop/)).toBeVisible()
  await page.getByRole('button', { name: /^Remove… the exception/ }).click()
  await page.getByRole('button', { name: 'Remove exception' }).click()
  await expect(page.getByText(/is Viewer in Demo Shop/)).toHaveCount(0)

  await page.getByRole('tab', { name: 'API tokens' }).click()
  await page.getByLabel('What is it for?').fill('My laptop')
  await page.getByLabel(/Plan deployments/).check()
  await page.getByRole('button', { name: 'Create the token' }).click()
  await expect(page.getByLabel('Token', { exact: true })).toHaveText(/^cpt_[\w-]{43}$/)
  await expect(page.getByRole('row', { name: /My laptop/ })).toContainText('plan deployments, read')
  await expectAccessible(page, 'tokens')
  await page.getByRole('button', { name: 'Revoke… My laptop' }).click()
  await page
    .getByRole('alertdialog')
    .getByRole('button', { name: /^Revoke/ })
    .click()
  // others can be there: the command line made one before
  await expect(page.getByRole('button', { name: 'Revoke… My laptop' })).toHaveCount(0)

  await page.getByRole('tab', { name: 'Audit log' }).click()
  await expect(page.getByRole('row', { name: /API token revoked/ }).first()).toContainText('Bob Developer (you)')
  await expect(page.getByRole('row', { name: /Member removed/ }).first()).toContainText('Carol Developer')
  await field(page, 'What').selectOption({ label: 'Member invited' })
  await expect(page.getByRole('row', { name: /Member invited/ }).first()).toContainText('carol-developer')
  await page.getByRole('button', { name: 'Check that nobody changed it' }).click()
  await expect(page.getByText(/entries are as they were written/)).toBeVisible()
  await expectAccessible(page, 'audit log')
})

test('a developer sees the people and nothing to change', async ({ page }) => {
  await signIn(page, 'member')
  await page.getByRole('navigation', { name: 'Main' }).getByRole('link', { name: 'Members and access' }).first().click()
  await expect(page.getByText('Your role: Developer.')).toBeVisible()
  await expect(page.getByRole('heading', { name: 'Invite somebody' })).toHaveCount(0)
  await expect(page.getByRole('tab', { name: 'Audit log' })).toHaveCount(0)
  await expect(page.getByRole('button', { name: 'Leave…' })).toBeVisible()
})

test('an old invitation says so', async ({ page }) => {
  await page.goto(`/invite#cpi_${'x'.repeat(43)}`)
  await page.getByRole('link', { name: 'Sign in' }).click()
  await signIn(page, 'member')
  await page.getByRole('link', { name: 'Open it' }).click()
  await expect(page.getByRole('main').getByRole('alert')).toContainText('not valid any more')
})

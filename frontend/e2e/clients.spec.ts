import { expect, test } from '@playwright/test'

import { expectAccessible, signIn } from './helpers'

/** A team that works for others: a client, what belongs to it, and one of its people. */
test('an agency gives a client its projects, and its people see nothing else', async ({ page, browser }) => {
  await signIn(page, 'owner')
  const name = `Delta Pharmacy ${Date.now() % 100_000}`
  await page.getByRole('navigation', { name: 'Main' }).getByRole('link', { name: 'Members and access' }).first().click()
  await page.getByRole('tab', { name: 'Clients' }).click()
  await page.getByLabel('Name of the client').fill(name)
  await page.getByLabel('Language of its reports').selectOption('ar')
  await page.getByRole('button', { name: 'Add the client' }).click()
  await page.getByRole('link', { name, exact: true }).click()
  await expect(page.getByRole('heading', { level: 1, name })).toBeVisible()

  await page.getByLabel('A project for this client').selectOption({ label: 'Demo Shop' })
  await page.getByRole('button', { name: 'Give to this client' }).first().click()
  await expect(page.getByRole('main').getByRole('link', { name: 'Demo Shop' })).toBeVisible()
  await expectAccessible(page, 'a client')

  await page.getByRole('link', { name: 'Invite somebody of this client' }).click()
  await expect(page.getByLabel('Sees')).toHaveValue(/.+/)
  await expect(page.getByLabel('Role', { exact: true })).toHaveValue('VIEWER')
  await expect(page.getByLabel('Role', { exact: true }).locator('option')).toHaveText(['Developer', 'Approver', 'Viewer'])
  const person = `hoda-${Date.now()}@example.com`
  await page.getByLabel('Email address or GitHub login').fill(person)
  await page.getByRole('button', { name: 'Make the link' }).click()
  const link = (await page.getByLabel('Invitation link').textContent()) ?? ''

  // ───────────── somebody of the client, in a browser of their own
  const theirs = await browser.newContext()
  const guest = await theirs.newPage()
  await guest.goto(link)
  await guest.getByRole('link', { name: 'Sign in' }).click()
  await guest.getByLabel('Email').fill(person)
  await guest.getByLabel('Name (optional)').fill('Hoda')
  await guest
    .locator('form')
    .filter({ has: guest.getByLabel('Email') })
    .getByRole('button')
    .click()
  await expect(guest.getByText(`You will see the projects of ${name}`)).toBeVisible()
  await guest.getByRole('button', { name: 'Join the team' }).click()
  await expect(guest.getByText(`You see the projects of ${name}`)).toBeVisible()
  await expect(guest.getByRole('tab', { name: 'Clients' })).toBeHidden()
  await expect(guest.getByRole('table', { name: 'People in this team' }).getByText('Alice')).toBeHidden()

  await guest.getByRole('link', { name: 'Report of this month' }).click()
  await expect(guest.getByRole('heading', { level: 1 })).toContainText('تقرير')
  await expect(guest.getByRole('main').locator('[lang="ar"]').first()).toHaveAttribute('dir', 'rtl')
  await expectAccessible(guest, 'a report in Arabic')
  await guest.getByRole('main').getByRole('link', { name: 'English' }).click()
  await expect(guest.getByRole('heading', { level: 1, name: `Report for ${name}` })).toBeVisible()
  await guest.getByRole('navigation', { name: 'Main' }).getByRole('link', { name: 'Demo Shop' }).click()
  await guest.getByRole('link', { name: 'Handover sheet' }).click()
  await expect(guest.getByRole('heading', { level: 1, name: 'Handover of Demo Shop' })).toBeVisible()
  await expectAccessible(guest, 'a handover sheet')
  // they leave by themselves, and the page of a team they are not in any more is not where they land
  await guest.getByRole('navigation', { name: 'Main' }).getByRole('link', { name: 'Members and access' }).last().click()
  await guest.getByRole('button', { name: 'Leave…' }).click()
  await guest.getByRole('alertdialog').getByRole('button', { name: 'Leave the team' }).click()
  await expect(guest).toHaveURL(/\/dashboard$/)
  await theirs.close()

  // ───────────── and everything as before
  await page.reload()
  await page.getByRole('tab', { name: 'Clients' }).click()
  await page.getByRole('link', { name, exact: true }).click()
  await page.getByRole('button', { name: 'Take back Demo Shop' }).click()
  await expect(page.getByText('No project belongs to this client yet.')).toBeVisible()
  await page.getByRole('button', { name: 'Remove the client…' }).click()
  await page.getByRole('alertdialog').getByRole('button', { name: 'Remove the client' }).click()
  await expect(page).toHaveURL(/tab=clients/)
  await expect(page.getByRole('link', { name, exact: true })).toBeHidden()
})

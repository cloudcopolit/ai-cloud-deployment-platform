import { expect, test } from '@playwright/test'

import { API, expectAccessible, OPS, signInAsNew, staffPage } from './helpers'

test('everybody reads the prices and counts them for their own case', async ({ page }) => {
  await page.goto('/prices')
  await expect(page.getByRole('heading', { name: 'You pay for what runs' })).toBeVisible()
  const plans = page.getByRole('region', { name: 'Plans' })
  await expect(plans.getByRole('heading', { name: 'Agency' })).toBeVisible()
  await expectAccessible(page, 'prices')

  const total = page.getByRole('row', { name: /CloudPilot, together/ })
  await expect(total).toContainText('$39.00') // one project and a tenth of $100
  await page.getByLabel('Projects that run').fill('12')
  await expect(total).toContainText('$358.00') // twelve projects
  await expect(total).toContainText('$238.00') // cheaper with the plan for many
  await page.getByLabel('Your own servers').fill('')
  await expect(page.getByText('Fill in every number')).toBeVisible()
})

test('support looks at a team only while its owner allows it, and changes nothing', async ({ browser, page }) => {
  await signInAsNew(page, 'Hala Fathy')
  await page.getByRole('navigation', { name: 'Main' }).getByRole('link', { name: 'Members and access' }).click()
  const panel = page.getByRole('region', { name: 'Let CloudPilot’s support look' })
  await expect(panel).toBeVisible()
  const team = await page.getByRole('main').getByRole('heading', { level: 1 }).innerText()
  const id = new URL(page.url()).pathname.split('/')[2]

  const staff = await staffPage(browser, 'mona')
  await expect(staff.getByRole('heading', { name: 'Overview' })).toBeVisible()
  await staff.goto(`${OPS}/customers/${id}`)
  await expect(staff.getByRole('heading', { name: team, level: 1 })).toBeVisible()
  await expect(staff.getByRole('button', { name: 'Look at their pages' })).toHaveCount(0)

  await panel.getByLabel('For how long').selectOption({ label: 'One hour' })
  await panel.getByRole('button', { name: 'Allow' }).click()
  await expect(panel.getByText('Allowed until')).toBeVisible()

  await staff.reload()
  await staff.getByRole('button', { name: 'Look at their pages' }).click()
  const dialog = staff.getByRole('dialog')
  await expectAccessible(staff, 'console, before a visit')
  await dialog.getByLabel('Why').fill('Ticket 214: a plan that waits')
  await dialog.getByRole('button', { name: 'Go on' }).click()
  const door = staff.waitForEvent('popup')
  await dialog.getByRole('link', { name: 'Open their pages' }).click()
  const visit = await door
  await expect(visit).toHaveURL(/\/support$/) // the key is no longer in the address
  await visit.getByRole('button', { name: 'Look at the pages' }).click()
  await expect(visit.getByText(`You look at ${team} as CloudPilot’s support`)).toBeVisible()
  await expectAccessible(visit, 'a visit of support')

  const web = new URL(visit.url()).origin
  await visit.goto(`${web}/team/${id}`)
  await expect(visit.getByRole('heading', { name: team, level: 1 })).toBeVisible()
  await expect(visit.getByRole('button', { name: 'Make the link' })).toHaveCount(0)
  const answer = await visit.request.post(`${API}/teams/${id}/projects`, {
    data: { name: 'Not mine' }
  })
  expect(answer.status()).toBe(403)

  // the owner sees who looked and why, and ends it
  await page.reload()
  await expect(panel.getByRole('cell', { name: 'Ticket 214: a plan that waits' })).toBeVisible()
  await panel.getByRole('button', { name: 'End it now…' }).click()
  await page.getByRole('alertdialog').getByRole('button', { name: 'End it', exact: true }).click()
  await expect(panel.getByRole('button', { name: 'Allow' })).toBeVisible()
  await visit.goto(`${web}/dashboard`)
  await expect(visit).toHaveURL(/\/login/)
})

test('an incident is on the status page and on the pages of customers until it is over', async ({ browser, page }) => {
  const staff = await staffPage(browser, 'mona')
  await expect(staff.getByRole('heading', { name: 'Overview' })).toBeVisible()
  await staff.goto(`${OPS}/announcements`)
  await staff.getByRole('button', { name: 'Announce' }).click()
  const title = `Slow analyses ${Date.now()}`
  const dialog = staff.getByRole('dialog')
  await dialog.getByLabel('Title').fill(title)
  await dialog.getByLabel('Analysis of repositories').check()
  await dialog.getByLabel('What customers read').fill('They take longer than usual. Nothing is lost.')
  await expectAccessible(staff, 'console, announce')
  await dialog.getByRole('button', { name: 'Announce it' }).click()
  await expect(staff.getByRole('heading', { name: title })).toBeVisible()

  // the API keeps an answer for some seconds
  await expect(async () => {
    await page.goto('/status')
    await expect(page.getByRole('heading', { name: title })).toBeVisible({ timeout: 1_000 })
  }).toPass({ timeout: 30_000 })
  await expect(page.getByRole('listitem').filter({ hasText: 'Analysis of repositories' })).toContainText('Has a problem')
  await expectAccessible(page, 'status')
  await signInAsNew(page, 'Ziad Adel')
  await expect(page.getByText(title)).toBeVisible()

  await staff.getByRole('listitem').filter({ hasText: title }).getByRole('button', { name: 'Say more' }).click()
  await dialog.getByLabel('What is new').fill('They are as fast as before.')
  await dialog.getByLabel('It is over').check()
  await dialog.getByRole('button', { name: 'Say it' }).click()
  await expect(staff.getByRole('listitem').filter({ hasText: title })).toContainText('Over')
  await expect(async () => {
    await page.goto('/dashboard')
    await expect(page.getByText(title)).toHaveCount(0, { timeout: 1_000 })
  }).toPass({ timeout: 30_000 })
})

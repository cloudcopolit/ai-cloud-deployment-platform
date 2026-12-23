import { expect, test } from '@playwright/test'

import { expectAccessible, field, openDemoProject, signIn } from './helpers'

test('turn on the check from outside for one environment', async ({ page }) => {
  await signIn(page, 'owner')
  await openDemoProject(page)
  await page.getByRole('navigation', { name: 'Project' }).getByRole('link', { name: 'Environments' }).click()
  // the page before has links to environments too
  await expect(page.getByRole('heading', { name: 'Environments', level: 1 })).toBeVisible()
  const dev = page.getByRole('main').getByRole('link', { name: 'dev', exact: true })
  const create = page.getByRole('button', { name: 'Create environment' })
  await expect(dev.or(create).first()).toBeVisible()
  if (await dev.count()) await dev.first().click()
  else await create.click()

  await page.getByRole('tab', { name: 'Alerts' }).click()
  const outside = page.getByRole('checkbox', { name: /Open the application from outside once a minute/ })
  // nothing is watched before somebody asks for it
  await expect(outside).not.toBeChecked()
  await outside.check()
  await expect(page.getByText('Not saved yet:')).toBeVisible()
  await page.getByRole('button', { name: 'Save', exact: true }).click()
  await expect(page.getByText('Saved. It counts from now on.')).toBeVisible()
  await expectAccessible(page, 'alerts')
  await page.reload()
  await expect(outside).toBeChecked()
  await outside.uncheck()
  await page.getByRole('button', { name: 'Save', exact: true }).click()
  await expect(page.getByText('Saved. It counts from now on.')).toBeVisible()
})

test('a webhook gets its key once, and can be removed', async ({ page }) => {
  await signIn(page, 'owner')
  await page.getByRole('navigation', { name: 'Main' }).getByRole('link', { name: 'Members and access' }).click()
  await page.getByRole('tab', { name: 'Notifications' }).click()
  await expect(page).toHaveURL(/tab=notifications/)
  await field(page, 'Where').selectOption({ label: 'A webhook' })
  await field(page, 'Address').fill('https://hooks.example.com/cloudpilot')
  await page.getByRole('button', { name: 'Add', exact: true }).click()
  await expect(page.getByLabel('Signing key')).toHaveText(/^\w{64}$/)
  // the address is a key too: only the host is shown
  const row = page.getByRole('row', { name: /hooks\.example\.com/ })
  await expect(row).toContainText('Webhook')
  await expect(row).not.toContainText('/cloudpilot')
  await expectAccessible(page, 'notifications')

  await page.reload()
  await expect(page.getByLabel('Signing key')).toHaveCount(0)
  await page.getByRole('button', { name: 'Remove… hooks.example.com' }).click()
  await page.getByRole('alertdialog').getByRole('button', { name: 'Remove', exact: true }).click()
  await expect(page.getByText('Nobody is told yet')).toBeVisible()
})

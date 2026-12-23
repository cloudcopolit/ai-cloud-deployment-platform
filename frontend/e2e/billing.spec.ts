import { expect, test } from '@playwright/test'

import { expectAccessible, field, signInAsNew } from './helpers'

test('choose a plan, set limits, go back to Free, and close the team', async ({ page }) => {
  await signInAsNew(page, 'Nadia Payer')
  await page.getByRole('navigation', { name: 'Main' }).getByRole('link', { name: 'Members and access' }).first().click()
  await page.getByRole('tab', { name: 'Billing' }).click()
  await expect(page.getByText('Nothing to pay this month')).toBeVisible()
  await expectAccessible(page, 'billing')

  // a plan that costs something asks who pays, once
  const plans = page.getByRole('region', { name: 'Plan', exact: true })
  await expect(plans.getByRole('listitem').filter({ hasText: 'Your plan' })).toContainText('Free')
  await plans.getByRole('button', { name: 'Choose Pro' }).click()
  const dialog = page.getByRole('dialog')
  await dialog.getByRole('button', { name: 'Change to Pro' }).click()
  await expect(dialog.getByRole('alert')).toContainText('An invoice needs a name.')
  await expectAccessible(page, 'choosing a plan')
  await dialog.getByLabel('Who are the invoices for?').fill('Nadia Trading')
  await dialog.getByRole('button', { name: 'Change to Pro' }).click()
  await expect(dialog).toBeHidden()
  await expect(plans.getByRole('listitem').filter({ hasText: 'Your plan' })).toContainText('Pro')
  await expect(page.getByText('No invoice yet')).toBeVisible()
  await expect(field(page, 'Name')).toHaveValue('Nadia Trading')

  // a budget that stops plans, and it is still there after a reload
  await field(page, 'Budget for AWS, in dollars a month (optional)').fill('120')
  await page.getByLabel('A plan that goes above the budget cannot be approved').check()
  await page.getByRole('button', { name: 'Save', exact: true }).click()
  await expect(page.getByText('Saved.', { exact: true })).toBeVisible()
  await page.reload()
  await expect(field(page, 'Budget for AWS, in dollars a month (optional)')).toHaveValue('120')
  await expect(page.getByLabel('A plan that goes above the budget cannot be approved')).toBeChecked()

  await plans.getByRole('button', { name: 'Choose Free' }).click()
  await dialog.getByRole('button', { name: 'Change to Free' }).click()
  await expect(dialog).toBeHidden()
  await expect(plans.getByRole('listitem').filter({ hasText: 'Your plan' })).toContainText('5 a month')

  // the end: nothing runs and nothing is owed
  await page.getByRole('tab', { name: 'Members' }).click()
  await page.getByRole('link', { name: 'Close the team…' }).click()
  await expect(page.getByRole('heading', { name: 'Nothing runs any more' })).toBeVisible()
  await expectAccessible(page, 'closing a team')
  await page.getByRole('button', { name: /^Close Nadia Payer/ }).click()
  const last = page.getByRole('alertdialog')
  const name = await last.locator('label').textContent()
  await last.getByRole('textbox').fill(name!.replace(/^Type (.*) to go on$/, '$1'))
  await last.getByRole('button', { name: 'Close the team' }).click()
  await expect(page.getByRole('heading', { name: 'Overview' })).toBeVisible()
  await expect(page.getByRole('navigation', { name: 'Main' }).getByRole('link', { name: 'Members and access' })).toHaveCount(0)
})

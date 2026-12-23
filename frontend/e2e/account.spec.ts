import { expect, test } from '@playwright/test'

import { expectAccessible, signIn } from './helpers'

test('everybody can read the terms and the privacy policy', async ({ page }) => {
  await page.goto('/')
  await page.getByRole('contentinfo').getByRole('link', { name: 'Privacy policy' }).click()
  await expect(page.getByRole('heading', { name: 'Privacy policy', level: 1 })).toBeVisible()
  await expect(page.getByText(/Draft of .*, not in force yet/)).toBeVisible()
  await expectAccessible(page, 'privacy policy')
  await page.getByRole('contentinfo').getByRole('link', { name: 'Terms of service' }).click()
  await expect(page.getByRole('heading', { name: 'Terms of service', level: 1 })).toBeVisible()
  await expectAccessible(page, 'terms of service')
})

test('somebody closes their account and is gone', async ({ page }) => {
  // a person of their own: the others are needed by the other tests
  await page.goto('/login')
  await page.getByLabel('Email').fill(`leaver-${Date.now()}@example.com`)
  await page.getByLabel('Name (optional)').fill('Lea Ver')
  await page
    .locator('form')
    .filter({ has: page.getByLabel('Email') })
    .getByRole('button')
    .click()
  await page.getByRole('link', { name: /Lea Ver/ }).click()
  await expect(page.getByRole('heading', { name: 'Your account', level: 1 })).toBeVisible()
  await expectAccessible(page, 'account')
  await page.getByRole('button', { name: 'Close my account…' }).click()
  const dialog = page.getByRole('alertdialog')
  await dialog.getByRole('button', { name: 'Close my account' }).click()
  await expect(dialog.getByRole('alert')).toContainText('exactly as it is written')
  await dialog.getByLabel(/^Type /).fill('close my account')
  await dialog.getByRole('button', { name: 'Close my account' }).click()
  await expect(page).toHaveURL(/\/$/)
  await page.goto('/account')
  await expect(page).toHaveURL(/\/login/)
})

test('on a phone the menu leads everywhere', async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 740 })
  await signIn(page, 'member')
  await page.getByRole('button', { name: 'Menu' }).click()
  const menu = page.getByRole('dialog', { name: 'Menu' })
  await expectAccessible(page, 'menu on a phone')
  await menu.getByRole('link', { name: 'AWS accounts' }).click()
  await expect(page.getByRole('heading', { name: 'AWS accounts', level: 1 })).toBeVisible()
  await expect(menu).toBeHidden()
})

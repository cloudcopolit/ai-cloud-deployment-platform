import AxeBuilder from '@axe-core/playwright'
import { expect, test, type Page } from '@playwright/test'

/* The component book (src/app/(design)). Start the application with DESIGN_PREVIEW=true
   and give its address in E2E_DESIGN_URL; no API is needed. */
const URL = process.env.E2E_DESIGN_URL
test.skip(!URL, 'needs E2E_DESIGN_URL')

const decision = (page: Page, name: string) => page.getByRole('region', { name })

test('an approval needs both ticks when data is deleted', async ({ page }) => {
  await page.goto(`${URL}/design/components`)
  const panel = decision(page, 'Release to production?').first()
  const approve = panel.getByRole('button', { name: 'Approve for production' })
  await expect(approve).toBeDisabled()
  await panel.getByLabel(/I read the changes/).check()
  await expect(approve).toBeDisabled()
  await panel.getByLabel(/I know that data is deleted: cache/).check()
  await expect(approve).toBeEnabled()
  await expect(decision(page, 'This plan is approved')).toContainText('Omar Khaled (you)')
})

test('a rejection without a reason is not sent', async ({ page }) => {
  await page.goto(`${URL}/design/components`)
  await page.getByRole('button', { name: 'Reject…' }).first().click()
  const dialog = page.getByRole('alertdialog')
  // the way back has the focus, so that Enter does nothing by accident
  await expect(dialog.getByRole('button', { name: 'Go back' })).toBeFocused()
  await dialog.getByRole('button', { name: 'Reject' }).click()
  await expect(dialog.getByRole('alert')).toContainText('Write a reason')
  await expect(dialog.getByLabel('Why?')).toHaveAttribute('aria-invalid', 'true')
  await dialog.getByLabel('Why?').fill('Empty the queue first.')
  await dialog.getByRole('button', { name: 'Reject' }).click()
  await expect(dialog).toBeHidden()
})

test('people without the right, and the one who asked, see why they cannot approve', async ({ page }) => {
  await page.goto(`${URL}/design/components`)
  const viewer = decision(page, 'Release to staging?')
  await expect(viewer.getByText('Your role does not approve plans.')).toBeVisible()
  await expect(viewer.getByRole('button', { name: /^Approve/ })).toHaveCount(0)
  const asked = decision(page, 'Release to production-eu?')
  await expect(asked.getByText(/Somebody else has to approve it/)).toBeVisible()
  await expect(asked.getByRole('button', { name: /^Approve/ })).toHaveCount(0)
})

test('the keyboard reaches everything: skip link, list with search', async ({ page }) => {
  await page.goto(`${URL}/design/components`)
  await page.keyboard.press('Tab')
  await expect(page.getByRole('link', { name: 'Skip to the content' })).toBeFocused()
  await page.keyboard.press('Enter')
  await expect(page.locator('#main')).toBeFocused()

  const repository = page.getByLabel('Repository')
  await repository.focus()
  await page.keyboard.press('Enter')
  await page.keyboard.type('gift')
  await page.keyboard.press('Enter')
  await expect(repository).toHaveText(/gift-cards/)
  await expect(repository).toBeFocused()
})

test('a search shows only the answer to the last question', async ({ page }) => {
  await page.goto(`${URL}/design/components`)
  const search = page.getByRole('searchbox', { name: 'Search the guide' })
  await search.pressSequentially('own', { delay: 30 })
  await search.fill('roll')
  await expect(page.getByText('1 found')).toBeVisible()
  await expect(page.getByText('Roll back a release')).toBeVisible()
  await expect(page.getByText('Use your own server')).toHaveCount(0)
  await search.fill('fail')
  await expect(page.getByRole('alert').filter({ hasText: 'The search does not answer.' })).toBeVisible()
})

test('a form says what is not saved, keeps errors at the field and tells when it is saved', async ({ page }) => {
  await page.goto(`${URL}/design/components`)
  const copies = page.getByLabel('Copies')
  await copies.fill('40')
  await expect(page.getByText('Not saved yet: copies')).toBeVisible()
  await page.getByRole('button', { name: 'Save', exact: true }).click()
  await expect(copies).toBeFocused()
  await expect(copies).toHaveAccessibleDescription(/At most 20 copies/)
  await copies.fill('4')
  await page.getByRole('button', { name: 'Save', exact: true }).click()
  await expect(page.getByText('Saved. The next deployment uses these settings.')).toBeVisible()
  await expect(copies).toHaveValue('4')
})

for (const path of ['components'])
  for (const scheme of ['light', 'dark'] as const)
    test(`${path}, ${scheme}: no accessibility finding, no script error, nothing wider than the page`, async ({ page }) => {
      const errors: string[] = []
      page.on('pageerror', (error) => errors.push(String(error)))
      page.on('console', (message) => message.type() === 'error' && errors.push(message.text()))
      await page.addInitScript((theme) => localStorage.setItem('theme', theme), scheme)
      await page.goto(`${URL}/design/${path}`)
      await expect(page.locator('h1')).toHaveCount(1)
      const { violations } = await new AxeBuilder({ page }).analyze()
      expect(violations.map((v) => `${v.id}: ${v.nodes[0]?.target}`)).toEqual([])
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true)
      expect(errors).toEqual([])
    })

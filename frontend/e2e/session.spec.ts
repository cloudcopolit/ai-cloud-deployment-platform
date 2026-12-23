import { expect, test, type BrowserContext, type Page } from '@playwright/test'

import { expectAccessible, field } from './helpers'

/* People of their own: these tests end sessions, and the other tests need theirs. */
async function signInAs(page: Page, email: string) {
  await field(page, 'Email').fill(email)
  await field(page, 'Name (optional)').fill('Sara Session')
  await page.getByRole('button', { name: 'Sign in with an address' }).click()
}

const somebody = () => `session-${Date.now()}-${Math.floor(Math.random() * 1e6)}@example.com`

async function setKey(context: BrowserContext, baseURL: string, value: string) {
  await context.addCookies([{ name: 'access_token', value, url: baseURL, httpOnly: true }])
}

test('a link in a message leads through the sign-in to its page', async ({ page }) => {
  await page.goto('/account?from=message')
  await expect(page).toHaveURL(/\/login\?next=/)
  await signInAs(page, somebody())
  await expect(page).toHaveURL(/\/account\?from=message$/)
  await expect(page.getByRole('heading', { name: 'Your account', level: 1 })).toBeVisible()
})

test('an address of another site is never the way back', async ({ page }) => {
  await page.goto('/login?next=https://evil.example/steal')
  await signInAs(page, somebody())
  await expect(page).toHaveURL(/\/dashboard$/)
})

test('a session that is worth nothing ends at the sign-in, not in a loop', async ({ page, context, baseURL }) => {
  await setKey(context, baseURL ?? '', 'cpu_this-session-never-existed')
  await page.goto('/account')
  await expect(page).toHaveURL(/\/login\?next=%2Faccount$/)
  await expect(page.getByRole('heading', { name: 'Sign in to CloudPilot' })).toBeVisible()
  expect((await context.cookies()).filter((c) => c.name === 'access_token' && c.value)).toEqual([])
})

test('a session that ends while somebody works loses nothing of the work', async ({ page, browser }) => {
  const email = somebody()
  await page.goto('/login')
  await signInAs(page, email)
  await expect(page.getByRole('heading', { name: 'Overview' })).toBeVisible()
  await page.getByRole('button', { name: 'New project' }).click()
  await field(page, 'Project name').fill('Kept while away')

  // the same person ends every session from another device
  const other = await browser.newContext()
  const device = await other.newPage()
  await device.goto('/login?next=/account')
  await signInAs(device, email)
  await device.getByRole('button', { name: 'Sign out everywhere…' }).click()
  await device.getByRole('button', { name: 'Sign out everywhere', exact: true }).click()
  await expect(device).toHaveURL(/\/login$/)
  await other.close()

  await page.getByRole('button', { name: /Create project/ }).click()
  const dialog = page.getByRole('alertdialog', { name: 'Your session has ended' })
  await expect(dialog).toBeVisible()
  await expectAccessible(page, 'session ended')
  await expect(page.getByLabel('Project name')).toHaveValue('Kept while away')

  const opening = page.waitForEvent('popup')
  await dialog.getByRole('button', { name: 'Sign in again' }).click()
  const small = await opening
  await signInAs(small, email)
  // what was asked before is done now, without asking again
  await expect(page.getByRole('heading', { name: 'Kept while away', level: 1 })).toBeVisible()
  await expect(dialog).toBeHidden()
})

test('a script that somebody plants in a page does not run', async ({ page }) => {
  // as if a name or a log line had been written into the page as markup
  const planted = '<script>window.planted = 1</script><img src="/nothing.png" onerror="window.planted = 2">'
  await page.route('**/login', async (route) => {
    const answer = await route.fetch()
    await route.fulfill({ response: answer, body: (await answer.text()).replace('<body', `${planted}<body`) })
  })
  const blocked: string[] = []
  page.on('console', (message) => {
    if (message.text().includes('Content Security Policy')) blocked.push(message.text())
  })
  await page.goto('/login')
  await expect.poll(() => blocked.length).toBeGreaterThanOrEqual(2)
  expect(await page.evaluate(() => (window as unknown as { planted?: number }).planted)).toBeUndefined()
})

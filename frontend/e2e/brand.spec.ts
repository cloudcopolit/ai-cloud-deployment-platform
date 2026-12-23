import { expect, test } from '@playwright/test'
import { expectAccessible, signIn } from './helpers'

for (const colorScheme of ['light', 'dark'] as const) {
  test(`landing page explains the product and passes axe (${colorScheme})`, async ({ page }) => {
    await page.emulateMedia({ colorScheme })
    await page.goto('/')
    await expect(page.getByRole('heading', { level: 1 })).toHaveText('Know what changes in your cloud before it changes')
    for (const section of [
      'How it works',
      'Your AWS account, or your own server',
      'What stays in your hands',
      'What it understands'
    ]) {
      await expect(page.getByRole('heading', { name: section, level: 2 })).toBeVisible()
    }
    await expect(page.getByRole('banner').getByRole('link', { name: 'Sign in' })).toBeVisible()
    await expectAccessible(page, `landing-${colorScheme}`)
  })

  test(`sign-in page carries the brand and passes axe (${colorScheme})`, async ({ page }) => {
    await page.emulateMedia({ colorScheme })
    await page.goto('/login')
    await expect(page.getByRole('heading', { name: 'Sign in to CloudPilot' })).toBeVisible()
    await expect(page.getByRole('link', { name: /Continue with GitHub/i })).toBeVisible()
    await expect(page.getByText(/graduation/i)).toHaveCount(0)
    await expectAccessible(page, `login-${colorScheme}`)
  })
}

test('agents page shows the crew, what each may do and what it never does', async ({ page }) => {
  await signIn(page, 'owner')
  await page.getByRole('navigation', { name: 'Main' }).getByRole('link', { name: 'Agents' }).click()
  await expect(page.getByRole('heading', { name: 'Agents', level: 1 })).toBeVisible()
  for (const name of ['Orchestrator', 'Analysis agent', 'Architect agent', 'Deployment engine']) {
    await expect(page.getByRole('main').getByText(name, { exact: true }).first()).toBeVisible()
  }
  await expect(page.getByRole('main').getByText('Never: Approves or deploys anything')).toBeVisible()
  await expectAccessible(page, 'agents')
})

test('landing page has no horizontal scroll on a phone @mobile', async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 800 })
  await page.goto('/')
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)
  expect(overflow).toBeLessThanOrEqual(0)
})

test('search engines find the public page and nothing else', async ({ page, request }) => {
  const robots = await (await request.get('/robots.txt')).text()
  expect(robots).toContain('Disallow: /projects')
  expect(robots).toContain('Sitemap: ')
  expect(await (await request.get('/sitemap.xml')).text()).toContain('<urlset')
  await page.goto('/')
  const image = await page.locator('meta[property="og:image"]').first().getAttribute('content')
  const preview = await request.get(new URL(image ?? '').pathname)
  expect(preview.headers()['content-type']).toBe('image/png')
  await page.goto('/login')
  await expect(page.locator('meta[name="robots"]').first()).toHaveAttribute('content', /noindex/)
})

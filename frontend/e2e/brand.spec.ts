import { expect, test } from '@playwright/test'
import { expectAccessible, signIn } from './helpers'

for (const colorScheme of ['light', 'dark'] as const) {
  test(`landing page explains the product and passes axe (${colorScheme})`, async ({ page }) => {
    await page.emulateMedia({ colorScheme })
    await page.goto('/')
    await expect(page.getByRole('heading', { level: 1 })).toHaveText('Know what changes in your cloud before it changes')
    // one look for everybody, whatever the device asks for
    await expect(page.locator('html')).toHaveClass(/dark/)
    for (const section of [
      'Built on AWS, in your own account',
      'Bring the stack you already have',
      'Skip the DevOps setup that slows you down',
      'One route from code to running app',
      'Ask from your editor. Approve on CloudPilot.',
      'Timed on a real AWS account',
      'Your AWS account, or your own server',
      'What stays in your hands',
      'See the plan for your own repository'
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
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)
  expect(overflow).toBeLessThanOrEqual(0)
})

test('nothing on the landing page starts before the plan is approved', async ({ page }) => {
  await page.goto('/')
  const board = page.getByRole('region', { name: 'Know what changes in your cloud before it changes' })
  await expect(board.getByRole('status')).toHaveText('Waiting for you')
  await board.getByRole('button', { name: 'Approve this plan' }).click()
  await expect(board.getByRole('status')).toHaveText('Working')
  await expect(board.getByRole('status')).toHaveText('Your app is live', { timeout: 15_000 })
  await expect(board.locator('.react-flow').getByText('Live', { exact: true })).toHaveCount(4)
  await board.getByRole('button', { name: 'Start again' }).click()
  await expect(board.getByRole('status')).toHaveText('Waiting for you')
})

test('without motion the landing page stands still and is complete', async ({ page }) => {
  await page.emulateMedia({ reducedMotion: 'reduce' })
  await page.goto('/')
  await expect(page.getByRole('list', { name: 'Works with' }).first().getByText('Next.js')).toBeVisible()
  // the rule of globals.css gives everything a hundredth of a millisecond; whatever is longer moves
  const moves = () => document.getAnimations().filter((one) => Number(one.effect?.getComputedTiming().endTime) > 1).length
  expect(await page.evaluate(moves)).toBe(0)
  await page.getByRole('button', { name: 'Approve this plan' }).click()
  await expect(page.getByText('Your app is live')).toBeVisible()
})

test.describe('without script', () => {
  test.use({ javaScriptEnabled: false })
  test('the landing page can be read whole', async ({ page }) => {
    await page.goto('/')
    await expect(page.getByRole('img', { name: /The design of this app/ })).toBeVisible()
    for (const text of ['host = os.environ.get', 'Stored data deleted', 'The release before', '18:03'])
      await expect(page.getByText(text).filter({ visible: true }).first()).toBeVisible()
  })
})

test('"Go to" finds a part of the landing page and a framework', async ({ page }) => {
  await page.goto('/')
  await expect(async () => {
    await page.keyboard.press('Control+k')
    await expect(page.getByRole('dialog')).toBeVisible({ timeout: 2000 })
  }).toPass()
  await page.keyboard.type('fastapi')
  await page.keyboard.press('Enter')
  await expect(page.getByText('Works with a Dockerfile and without one')).toBeVisible()
  await expect(page.getByRole('heading', { name: 'Bring the stack you already have' })).toBeInViewport()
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

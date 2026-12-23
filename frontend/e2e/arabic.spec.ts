import { expect, test, type Page } from '@playwright/test'

import { expectAccessible } from './helpers'

/** Sentences in English that stand in the Arabic part of the page. Names, code and texts that are
 *  marked as English do not count. */
async function leftInEnglish(page: Page): Promise<string[]> {
  return page.evaluate(() => {
    const found: string[] = []
    const walk = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT)
    for (let node = walk.nextNode(); node; node = walk.nextNode()) {
      const within = node.parentElement
      if (!within || within.closest('[lang]')?.getAttribute('lang') !== 'ar') continue
      if (within.closest('script, style, title, code, pre, bdi, strong')) continue
      if (/[A-Za-z]+ [a-z]{2,} [a-z]{2,}/.test(node.textContent ?? '')) found.push(node.textContent ?? '')
    }
    return found
  })
}

async function open(page: Page, path: string) {
  await page.goto(path)
  await expect(page.locator('html')).toHaveAttribute('dir', 'rtl')
  await expect(page.getByRole('heading', { level: 1 })).toBeVisible()
  expect(await leftInEnglish(page), path).toEqual([])
  expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth), `${path} is too wide`).toBeLessThanOrEqual(
    0
  )
  await expectAccessible(page, path)
}

test('the public pages speak Arabic, whole, and lead to each other', async ({ page }) => {
  const errors: string[] = []
  page.on('console', (message) => message.type() === 'error' && errors.push(message.text()))
  page.on('pageerror', (error) => errors.push(String(error)))

  for (const path of [
    '/ar',
    '/ar/prices',
    '/ar/status',
    '/ar/guide',
    '/ar/guide/start',
    '/ar/guide/billing',
    '/ar/login',
    '/ar/invite#an-invitation'
  ])
    await open(page, path)
  expect(errors).toEqual([])

  await page.goto('/')
  await expect(page.locator('html')).toHaveAttribute('dir', 'ltr')
  await expect(page.locator('link[rel="alternate"][hreflang="ar"]')).toHaveAttribute('href', /\/ar$/)
  await page.getByRole('link', { name: 'العربية' }).filter({ visible: true }).click()
  await expect(page).toHaveURL(/\/ar$/)
  await page.getByRole('contentinfo').getByRole('link', { name: 'الأسعار' }).click()
  await expect(page).toHaveURL(/\/ar\/prices$/)
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('تدفع مقابل ما يعمل')
})

test('a page nobody translated is in English and says so', async ({ page }) => {
  await open(page, '/ar/guide/cli')
  await expect(page.getByText('هذه الصفحة بالإنجليزية')).toBeVisible()
  await expect(page.getByRole('article')).toHaveCSS('direction', 'ltr')
})

test('somebody who reads Arabic signs in in Arabic, and can change to English', async ({ page }) => {
  await page.goto('/ar')
  await page.getByRole('banner').getByRole('link', { name: 'تسجيل الدخول' }).click()
  await expect(page).toHaveURL(/\/ar\/login\?next=/)
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('سجّل الدخول إلى CloudPilot')

  await page.getByRole('link', { name: 'English' }).click()
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('Sign in to CloudPilot')
  await page.goto('/login')
  await expect(page).toHaveURL(/\/login$/)
  await expect(page.locator('html')).toHaveAttribute('lang', 'en')
})

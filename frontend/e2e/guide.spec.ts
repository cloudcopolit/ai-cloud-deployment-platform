import { expect, test } from '@playwright/test'

import { expectAccessible, signIn } from './helpers'

test('everybody can read the guide, and an error code leads to its explanation', async ({ page }) => {
  await page.goto('/')
  await page.getByRole('contentinfo').getByRole('link', { name: 'Guide' }).click()
  await expect(page.getByRole('heading', { name: 'Guide', level: 1 })).toBeVisible()
  await expect(page.getByRole('search')).toHaveCount(0) // for people who are signed in
  await expectAccessible(page, 'guide')
  await page.getByRole('link', { name: 'Connect an AWS account' }).click()
  await expect(page.getByRole('heading', { name: 'What the stack creates' })).toBeVisible()
  await expectAccessible(page, 'guide page')

  await page.goto('/guide/problems#BUILD_FAILED')
  await expect(page.getByRole('heading', { name: 'The image was not built' })).toBeInViewport()
  await page.getByRole('article').getByRole('link', { name: 'base images' }).click()
  await expect(page.getByRole('heading', { name: 'Base images from Docker Hub' })).toBeInViewport()
  await page.setViewportSize({ width: 375, height: 800 })
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)
  ).toBeLessThanOrEqual(0)
  expect((await page.goto('/guide/nothing'))?.status()).toBeGreaterThanOrEqual(200)
  await expect(page.getByRole('heading', { name: 'There is no such page', level: 1 })).toBeVisible()
})

test('a question finds the passage that answers it', async ({ page }) => {
  await signIn(page, 'member')
  await page.getByRole('navigation', { name: 'Main' }).getByRole('link', { name: 'Guide' }).click()
  await page.getByRole('searchbox', { name: 'Search the guide' }).fill('how do I restore a backup of my database')
  await page.getByRole('button', { name: 'Search' }).click()
  const answers = page.getByRole('list', { name: 'Answers' })
  await expect(answers.getByRole('listitem').first()).toContainText('Restore a backup')
  await expectAccessible(page, 'guide search')
  await page.getByRole('searchbox', { name: 'Search the guide' }).fill('recommend a good restaurant')
  await page.getByRole('button', { name: 'Search' }).click()
  await expect(page.getByText('The guide has nothing about this.')).toBeVisible()
})

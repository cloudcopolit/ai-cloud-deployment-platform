import AxeBuilder from '@axe-core/playwright'
import { expect, type Page } from '@playwright/test'

export const API = process.env.E2E_API_URL ?? 'http://localhost:8100'

export const USERS = {
  owner: 'Alice — OWNER of Acme Startup',
  admin: 'Bob — ADMIN of Acme Startup',
  member: 'Carol — DEVELOPER of Acme Startup'
} as const

export async function signIn(page: Page, who: keyof typeof USERS) {
  await page.goto('/login')
  await page.getByLabel('Sign in as a seeded user').selectOption({ label: USERS[who] })
  await page.getByRole('button', { name: 'Developer sign-in' }).click()
  await expect(page.getByRole('heading', { name: 'Overview' })).toBeVisible()
}

/** Somebody new, with a team of their own that no other test uses. */
export async function signInAsNew(page: Page, name: string) {
  await page.goto('/login')
  await page.getByLabel('Email').fill(`${name.toLowerCase().replaceAll(' ', '-')}-${Date.now()}@example.com`)
  await page.getByLabel('Name (optional)').fill(name)
  await page
    .locator('form')
    .filter({ has: page.getByLabel('Email') })
    .getByRole('button')
    .click()
  await expect(page.getByRole('heading', { name: 'Overview' })).toBeVisible()
}

/** WCAG 2.2 A/AA rules; serious and critical violations fail the test. */
export async function expectAccessible(page: Page, label: string) {
  await expect(page).toHaveTitle(/.+/) // the title streams in after a client-side navigation
  const result = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21aa', 'wcag22aa']).analyze()
  const bad = result.violations.filter((v) => v.impact === 'serious' || v.impact === 'critical')
  expect(bad.map((v) => `${label}: ${v.id} (${v.nodes.length}) ${v.nodes[0]?.target.join(' ')}`)).toEqual([])
}

export async function openDemoProject(page: Page) {
  const menu = page.getByRole('button', { name: 'Menu' })
  if (await menu.isVisible()) await menu.click()
  await page.getByRole('navigation', { name: 'Main' }).getByRole('link', { name: 'Demo Shop' }).click()
  await expect(page.getByRole('heading', { name: 'Demo Shop', level: 1 })).toBeVisible()
  await expect(page.getByRole('heading', { name: 'Repositories' })).toBeVisible()
}

/** Connect (or open, if already connected) a fake-GitHub repository from the project page. */
export async function openRepository(page: Page, fullName: string) {
  const existing = page.getByRole('main').getByRole('link', { name: fullName, exact: true })
  if (await existing.count()) {
    await existing.click()
  } else {
    await askForRepository(page, fullName)
  }
  await expect(page.getByRole('heading', { name: fullName, level: 1 })).toBeVisible()
}

/** The first repository has its form on the page; for more of them it is one click away. */
export async function askForRepository(page: Page, fullName: string) {
  const more = page.getByText('Connect another repository')
  if (await more.count()) await more.click()
  await page.getByLabel('GitHub repository URL').fill(`https://github.com/${fullName}`)
  await page.getByRole('button', { name: 'Connect' }).click()
}

/** A form field of the page on screen. Next.js keeps earlier pages in the document, hidden. */
export function field(page: Page, label: string) {
  return page.getByLabel(label, { exact: true }).filter({ visible: true })
}

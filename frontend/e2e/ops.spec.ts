import { expect, test, type Browser, type Page } from '@playwright/test'

import { expectAccessible, field, openRepository, openDemoProject, signIn } from './helpers'

const OPS = process.env.E2E_OPS_URL ?? 'http://localhost:3210'

/** GitHub's page, played by the test: the code it gives back says who signed in. */
async function staffPage(browser: Browser, login: string): Promise<Page> {
  const page = await (await browser.newContext({ baseURL: OPS })).newPage()
  await page.route('**/api/auth/login', async (route) => {
    const sent = await route.fetch({ maxRedirects: 0 })
    const asked = new URL(sent.headers().location).searchParams
    const back = `${asked.get('redirect_uri')}?code=${login}&state=${asked.get('state')}`
    await route.fulfill({
      headers: { 'content-type': 'text/html', 'set-cookie': sent.headers()['set-cookie'] },
      body: `<meta http-equiv="refresh" content="0;url=${back}">`
    })
  })
  await page.goto('/')
  await expect(page).toHaveURL(`${OPS}/login`)
  await page.getByRole('link', { name: 'Sign in with GitHub' }).click()
  return page
}

/** Every change asks why. */
async function because(page: Page, button: string, reason = 'Ticket 4711') {
  const dialog = page.getByRole('dialog')
  await dialog.getByLabel('Why').fill(reason)
  await dialog.getByRole('button', { name: button, exact: true }).click()
  await expect(dialog).toBeHidden()
}

test.describe.configure({ mode: 'serial' })

test('only listed members of the organization get into the console', async ({ browser }) => {
  const outsider = await staffPage(browser, 'outsider')
  await expect(outsider.getByRole('alert').first()).toContainText('not a member of our organization')
  await expectAccessible(outsider, 'console sign-in')
  const stranger = await staffPage(browser, 'stranger')
  await expect(stranger.getByRole('alert').first()).toContainText('not on the list of staff')
  await stranger.goto('/customers')
  await expect(stranger).toHaveURL(`${OPS}/login`)
})

test('support pauses a customer, who learns why and can go on afterwards', async ({ browser, page }) => {
  const problems: string[] = []
  const staff = await staffPage(browser, 'mona')
  staff.on('console', (message) => message.type() === 'error' && problems.push(message.text()))
  await expect(staff.getByRole('heading', { name: 'Overview' })).toBeVisible()
  await expectAccessible(staff, 'console overview')

  await staff.getByRole('link', { name: 'Customers' }).click()
  await staff.getByRole('searchbox', { name: 'Search customers' }).fill('alice@')
  await staff.getByRole('button', { name: 'Search' }).click()
  await staff.getByRole('link', { name: 'Acme Startup' }).click()
  await expect(staff.getByRole('heading', { name: 'Acme Startup', level: 1 })).toBeVisible()
  await expect(staff.getByRole('cell', { name: 'alice@example.com' })).toBeVisible()
  await expectAccessible(staff, 'console customer')

  await staff.getByRole('button', { name: 'Pause new work' }).click()
  await expectAccessible(staff, 'console dialog')
  await because(staff, 'Pause new work', 'We see a miner in your repository.')
  await expect(staff.getByText('New work of this team is paused')).toBeVisible()

  await signIn(page, 'owner')
  const notice = page.getByText('CloudPilot paused new work of Acme Startup')
  await expect(notice).toBeVisible()
  await expect(page.getByText('We see a miner in your repository.')).toBeVisible()

  await staff.getByRole('button', { name: 'Resume' }).click()
  await because(staff, 'Resume')
  await expect(staff.getByText('New work of this team is paused')).toHaveCount(0)
  await page.reload()
  await expect(page.getByRole('heading', { name: 'Overview' })).toBeVisible()
  await expect(notice).toHaveCount(0)
  // the content policy lets every script of the console run, and nothing else asks to
  expect(problems).toEqual([])
})

test('a switch stops new work, and the customer reads what staff wrote', async ({ browser, page }) => {
  const staff = await staffPage(browser, 'mona')
  await staff.getByRole('link', { name: 'Switches' }).click()
  await expectAccessible(staff, 'console switches')
  const analysis = staff.getByRole('listitem').filter({ hasText: 'No repository is analyzed' })
  await analysis.getByRole('button', { name: 'Turn off' }).click()
  await staff.getByLabel('What customers read').fill('GitHub has a problem.')
  await because(staff, 'Turn off')
  await expect(analysis.getByText('Off', { exact: true })).toBeVisible()

  await signIn(page, 'owner')
  await openDemoProject(page)
  await openRepository(page, 'e2e/fastapi-shop')
  await page.getByRole('button', { name: 'Analyze this commit' }).click()
  await expect(page.getByText('New analyses are paused for the moment. GitHub has a problem.')).toBeVisible()

  await analysis.getByRole('button', { name: 'Turn on' }).click()
  await because(staff, 'Turn on')
  await expect(analysis.getByText('On', { exact: true })).toBeVisible()
  await page.getByRole('button', { name: 'Analyze this commit' }).click()
  await expect(page.getByRole('heading', { name: 'Analysis', level: 1 })).toBeVisible()
})

test('a new superadmin needs a second person, and all of it is in a log nobody can change', async ({ browser }) => {
  const first = await staffPage(browser, 'mona')
  await first.getByRole('link', { name: 'Staff' }).click()
  await expectAccessible(first, 'console staff')
  await first.getByRole('button', { name: 'Add somebody' }).click()
  await field(first, 'GitHub login').fill('octocat')
  await field(first, 'Role').selectOption('SUPERADMIN')
  await because(first, 'Add somebody')
  await expect(first.getByText('It waits for a second person.')).toBeVisible()
  await expect(first.getByRole('cell', { name: 'octocat' })).toHaveCount(0)

  const second = await staffPage(browser, 'hubot')
  await second.getByRole('link', { name: 'Second person 1 waiting for you' }).click()
  await expect(second.getByRole('cell', { name: 'Make octocat a superadmin' })).toBeVisible()
  await expectAccessible(second, 'console changes')
  await second.getByRole('button', { name: 'Agree' }).click()
  await expect(second.getByText('by hubot')).toBeVisible()

  await second.getByRole('link', { name: 'Log' }).click()
  await expect(second.getByText('Nobody changed this log')).toBeVisible()
  await expect(second.getByRole('cell', { name: 'Team paused' }).first()).toBeVisible()
  await expectAccessible(second, 'console log')

  await second.getByRole('link', { name: 'Work', exact: true }).click()
  await second.getByRole('navigation', { name: 'State' }).getByRole('link', { name: 'All' }).click()
  await second.getByRole('group', { name: 'Work' }).getByRole('link', { name: 'Analysis' }).first().click()
  await expect(second.getByRole('heading', { name: /^Analysis of / })).toBeVisible()
  await expectAccessible(second, 'console work')

  await second.getByRole('button', { name: 'Sign out' }).click()
  await expect(second).toHaveURL(`${OPS}/login`)
  await second.goto('/')
  await expect(second).toHaveURL(`${OPS}/login`)
})

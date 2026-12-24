import { expect, test } from '@playwright/test'
import { askForRepository, expectAccessible, field, openDemoProject, openRepository, signIn } from './helpers'

test.describe.configure({ mode: 'serial' })

test('no other site can frame a page that approves changes', async ({ page }) => {
  const response = await page.goto('/')
  expect(response?.headers()['x-frame-options']).toBe('DENY')
  expect(response?.headers()['content-security-policy']).toContain("frame-ancestors 'none'")
})

test('connect a repository, pick a commit, watch the analysis live, read the report', async ({ page }) => {
  await signIn(page, 'owner')
  await expectAccessible(page, 'overview')
  await openDemoProject(page)
  await expectAccessible(page, 'project')

  await openRepository(page, 'e2e/fastapi-shop')
  await expect(page.getByLabel('Branch', { exact: true })).toHaveValue('main')
  // branch picker lists real (fake-GitHub) branches; commit picker preselects the head
  await expect(page.getByRole('radio', { name: /Add orders endpoint/ })).toBeChecked()
  await page.getByLabel('Branch', { exact: true }).selectOption('feature/payments')
  await expect(page.getByRole('radio', { name: /Payments work in progress/ })).toBeChecked()
  await page.getByLabel('Branch', { exact: true }).selectOption('main')
  await page.getByRole('radio', { name: /Initial FastAPI service/ }).check()
  await expectAccessible(page, 'repository')

  await page.getByRole('button', { name: 'Analyze this commit' }).click()
  await expect(page.getByRole('heading', { name: 'Analysis', level: 1 })).toBeVisible()
  await expect(page.getByRole('heading', { name: 'How we found it' })).toBeVisible({ timeout: 60_000 })

  // the live view shows which agents ran and every step
  await expect(page.getByRole('main').getByText('started the job')).toBeVisible()
  await expect(page.getByRole('main').getByText('checked the result')).toBeVisible()
  await expect(page.getByRole('main').getByText('Analysis agent', { exact: true })).toBeVisible()
  await expect(page.getByText('Scanned for committed secrets')).toBeVisible()
  await expect(page.getByText('No committed secrets found')).toBeVisible()

  // the report is built from the repository's real files
  const services = page.getByRole('region', { name: 'Services' })
  await expect(services.getByRole('row').nth(1)).toContainText('8000')
  await expect(services).toContainText('/health')
  await expect(page.getByText('CloudPilot can deploy this automatically.')).toBeVisible()
  await expectAccessible(page, 'analysis')
  // the agent trace: every step with its result, raw output one click away
  await expect(page.getByRole('progressbar', { name: 'Steps finished' })).toBeVisible()
  await page.getByRole('button', { name: /Read the repository/ }).click()
  await expect(page.getByText('← output')).toBeVisible()
  await page.emulateMedia({ colorScheme: 'dark' })
  await expectAccessible(page, 'analysis in the dark theme')
  await page.emulateMedia({ colorScheme: 'light' })

  // hand the report to the Architect agent; its proposal is drawn with official AWS icons
  await page.getByRole('button', { name: 'Propose a design' }).click()
  await expect(page.getByRole('heading', { name: /^Design, version \d+/ })).toBeVisible({ timeout: 30_000 })
  // the board builds itself while the Architect's reasoning streams in, then settles
  await expect(page.getByText('Thinking…')).toBeVisible()
  await expect(page.getByText(/How it was made, in \d+ steps/)).toBeVisible({ timeout: 30_000 })
  await expect(page.getByRole('list', { name: 'Reasoning steps' })).toContainText('Stopped for human approval')
  const diagram = page.getByRole('application', { name: /^Drawing of this design/ })
  await expect(diagram.getByRole('group', { name: /Internal balancer/ })).toBeVisible()
  await expect(diagram.locator('img[src="/aws-icons/ecs_service.svg"]')).toBeVisible()
  // the accessible alternative lists every component
  await expect(page.getByRole('region', { name: 'Why each part is there' })).toContainText('Amazon Elastic Container Service')
  // why: every requirement with its origin, and the ways to run it, weighed by the reader
  const requirements = page.getByRole('region', { name: 'What it has to do' })
  await expect(requirements.getByText('The code keeps data in PostgreSQL.')).toBeVisible()
  await expect(requirements.getByText(/^requirements\.txt/).first()).toBeVisible()
  const ways = page.getByRole('region', { name: 'Ways to run it' }).getByRole('listitem')
  await expect(ways.first()).toContainText('AWS, production')
  await page.getByLabel('Price', { exact: true }).selectOption({ label: 'Matters most' })
  for (const other of ['Stays up', 'Keeps data safe', 'Little work for you', 'Room to grow'])
    await page.getByLabel(other, { exact: true }).selectOption({ label: 'Does not matter' })
  await expect(ways.first()).toContainText('Your own server')
  await page.getByRole('button', { name: 'Back to our suggestion' }).click()
  await expect(ways.first()).toContainText('AWS, production')

  await diagram.getByRole('group', { name: /Internal balancer/ }).click()
  await expect(page.getByText('Why the Architect chose it')).toBeVisible()
  await page.keyboard.press('Escape')
  await expect(page.getByRole('dialog')).toHaveCount(0) // closed, incl. its exit animation
  await expectAccessible(page, 'design')
  const desktop = page.viewportSize()
  await page.setViewportSize({ width: 390, height: 844 })
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)
  ).toBeLessThanOrEqual(0)
  if (desktop) await page.setViewportSize(desktop)
  await page.emulateMedia({ colorScheme: 'dark' })
  await expectAccessible(page, 'design in the dark theme')
})

test('a blocked analysis asks a question and the answer unblocks it', async ({ page }) => {
  await signIn(page, 'owner')
  await openDemoProject(page)
  await openRepository(page, 'e2e/sqlite-notes')
  await page.getByRole('button', { name: 'Analyze this commit' }).click()
  await expect(page.getByRole('heading', { name: 'Only you know this' })).toBeVisible({ timeout: 60_000 })
  await expect(page.getByRole('region', { name: 'Stops the deployment' })).toBeVisible()
  await expectAccessible(page, 'blocked analysis')

  // the possible answers are choices, not a text box
  await page
    .getByRole('group', { name: /SQLite/ })
    .getByRole('radio', { name: /PostgreSQL/ })
    .check()
  await page.getByRole('button', { name: 'Analyze again with these answers' }).click()
  await expect(page.getByRole('heading', { name: 'Next: a design' })).toBeVisible({ timeout: 60_000 })
})

test('prepare an environment: size, variables, access and price before anything exists in AWS', async ({ page }) => {
  await signIn(page, 'owner')
  await openDemoProject(page)
  await page.getByRole('navigation', { name: 'Project' }).getByRole('link', { name: 'Environments' }).click()
  await expect(page.getByRole('heading', { name: 'Make the first environment' })).toBeVisible()
  await expect(page.getByText(/about \$\d+\.\d\d a month to AWS/).first()).toBeVisible()
  await expectAccessible(page, 'environments')
  await page.getByRole('button', { name: 'Create environment' }).click()
  await expect(page.getByRole('heading', { name: /^Demo Shop\s*dev$/, level: 1 })).toBeVisible()
  await expectAccessible(page, 'environment')

  await page.getByRole('tab', { name: 'Variables' }).click()
  await page.getByRole('button', { name: 'Add variable' }).click()
  await field(page, 'Name').fill('LOG_LEVEL')
  await expect(page.getByRole('checkbox', { name: /Secret/ })).not.toBeChecked()
  await field(page, 'Value').fill('info')
  await page.getByRole('button', { name: 'Save' }).click()
  const table = page.getByRole('table', { name: 'Variables of this environment' })
  await expect(table.getByRole('row', { name: /LOG_LEVEL/ })).toContainText('info')
  // a name that looks like a secret starts as one; without an AWS account there is nowhere to keep it
  await page.getByRole('button', { name: 'Add variable' }).click()
  await field(page, 'Name').fill('JWT_SECRET')
  await expect(page.getByRole('checkbox', { name: /Secret/ })).toBeChecked()
  await field(page, 'Value').fill('never-stored-here')
  await page.getByRole('button', { name: 'Save' }).click()
  await expect(page.getByRole('main').getByRole('alert')).toContainText('Choose an AWS account')
  await expectAccessible(page, 'variables')

  await page.getByRole('tab', { name: 'Size and access' }).click()
  await expect(page).toHaveURL(/tab=settings/)
  const price = page.getByText(/^\$\d+\.\d\d a month to AWS$/)
  await expect(price).toBeVisible()
  const before = await price.textContent()
  await field(page, 'Copies that always run').fill('3')
  await expect(price).not.toHaveText(before ?? '')
  await field(page, 'Addresses').fill('203.0.113.7')
  await page.getByRole('button', { name: 'Save', exact: true }).click()
  await page.reload()
  await expect(field(page, 'Addresses')).toHaveValue('203.0.113.7/32')
  await expect(field(page, 'Copies that always run')).toHaveValue('3')
  await expectAccessible(page, 'settings')

  await page.getByRole('tab', { name: 'Domain' }).click()
  await expect(page.getByRole('textbox', { name: 'Domain' })).toBeVisible()
  await expectAccessible(page, 'domain')
})

test('a site, an API and a worker in one repository become one environment', async ({ page }) => {
  await signIn(page, 'owner')
  await openDemoProject(page)
  await openRepository(page, 'e2e/shop-monorepo')
  await page.getByRole('button', { name: 'Analyze this commit' }).click()
  await expect(page.getByText('CloudPilot can deploy this automatically.')).toBeVisible({ timeout: 60_000 })
  await page.getByRole('button', { name: 'Propose a design' }).click()
  const diagram = page.getByRole('application', { name: /^Drawing of this design/ })
  for (const part of ['Static site', 'Background worker', 'ElastiCache'])
    await expect(diagram.getByRole('group', { name: new RegExp(part) })).toBeVisible({ timeout: 30_000 })
  await expect(page.getByText(/How it was made, in \d+ steps/)).toBeVisible({ timeout: 30_000 })
  await expectAccessible(page, 'several services')

  // each part can have its own size, and the price follows
  await page.goto('/dashboard')
  await openDemoProject(page)
  await page.getByRole('navigation', { name: 'Project' }).getByRole('link', { name: 'Environments' }).click()
  await page.getByRole('main').getByRole('link', { name: 'dev', exact: true }).first().click()
  // new code has nothing to follow before a person approved a first design here
  await page.getByRole('tab', { name: 'New code' }).click()
  await expect(page.getByText('Deploy this environment once first')).toBeVisible()
  await page.getByRole('tab', { name: 'Size and access' }).click()
  await page.getByRole('button', { name: 'Own size for worker' }).click()
  const size = page.getByRole('group', { name: 'Size of worker' })
  await size.getByLabel('Processor of one copy').selectOption({ label: '1 vCPU' })
  await expect(page.getByRole('heading', { name: 'Cache' })).toBeVisible()
  await expectAccessible(page, 'services')
  await page.getByRole('button', { name: 'Save', exact: true }).click()
  await page.reload()
  await expect(size.getByLabel('Processor of one copy')).toHaveValue('1024')
  await page.getByRole('button', { name: 'Use the shared size for worker' }).click()
  await page.getByRole('button', { name: 'Save', exact: true }).click()
  await page.reload()
  await expect(page.getByRole('button', { name: 'Own size for worker' })).toBeVisible()
})

test('a developer can analyze but cannot connect repositories', async ({ page }) => {
  await signIn(page, 'member')
  await openDemoProject(page)
  await expect(
    page
      .getByRole('main')
      .getByRole('link', { name: /Analyze a commit/ })
      .first()
  ).toBeVisible()
  await expect(page.getByText('Connect another repository')).toHaveCount(0)
})

test('another tenant’s project is not found, not forbidden', async ({ page }) => {
  await signIn(page, 'owner')
  await page.goto('/projects/00000000-0000-4000-8000-000000000000')
  await expect(page.getByRole('main').getByRole('alert')).toContainText('Not found')
})

test('the plan limit is explained when creating one project too many', async ({ page }) => {
  await signIn(page, 'owner')
  await page.getByRole('button', { name: 'New project' }).click()
  await page.getByLabel('Project name').fill('Second project')
  await page.getByRole('button', { name: 'Create project' }).click()
  await expect(page.getByRole('dialog').getByRole('alert')).toContainText('no room for one more')
})

test('the UI says so when the API is unreachable', async ({ page }) => {
  await signIn(page, 'owner')
  await openDemoProject(page)
  await page.route('**/projects/*/repositories', (route) => route.abort('connectionrefused'))
  await askForRepository(page, 'e2e/static-site')
  await expect(page.getByRole('main').getByRole('alert')).toContainText('cannot be reached')
})

test('mobile layout has no horizontal scroll @mobile', async ({ page }) => {
  await signIn(page, 'owner')
  await openDemoProject(page)
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)
  expect(overflow).toBeLessThanOrEqual(0)
})

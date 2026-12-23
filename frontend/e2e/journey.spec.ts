import { expect, test } from '@playwright/test'
import { expectAccessible, field, openDemoProject, openRepository, signIn } from './helpers'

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
  await expect(page.getByRole('heading', { name: 'Repository analysis' })).toBeVisible()
  await expect(page.getByRole('heading', { name: 'Agent activity' })).toBeVisible()
  await expect(page.getByText('Analysis finished.')).toBeVisible({ timeout: 60_000 })

  // the live view shows which agents ran and every step
  await expect(page.getByRole('main').getByText('started the job')).toBeVisible()
  await expect(page.getByRole('main').getByText('checked the result')).toBeVisible()
  await expect(page.getByRole('main').getByText('Analysis agent', { exact: true })).toBeVisible()
  await expect(page.getByText('Scanned for committed secrets')).toBeVisible()
  await expect(page.getByText('No committed secrets found')).toBeVisible()
  await expect(page.getByText('No language model used (deterministic)').first()).toBeVisible()

  // the report is built from the repository's real files
  const services = page.getByRole('table', { name: 'Detected services' })
  await expect(services.getByRole('row', { name: /fastapi-shop/ })).toContainText('8000')
  await expect(services).toContainText('/health')
  await expect(page.getByText('CloudPilot can deploy this automatically.')).toBeVisible()
  await expectAccessible(page, 'analysis')
  // the agent trace: every step with its result, raw output one click away
  await expect(page.getByRole('progressbar', { name: 'Steps finished' })).toBeVisible()
  await page.getByRole('button', { name: /Read the repository/ }).click()
  await expect(page.getByText('← output')).toBeVisible()
  await page.emulateMedia({ colorScheme: 'dark' })
  await expectAccessible(page, 'analysis-black')
  await page.emulateMedia({ colorScheme: 'light' })

  // hand the report to the Architect agent; its proposal is drawn with official AWS icons
  await page.getByRole('button', { name: /Propose (an )?architecture/ }).click()
  await expect(page.getByRole('heading', { name: /Architecture · version \d+/ })).toBeVisible({ timeout: 30_000 })
  // the board builds itself while the Architect's reasoning streams in, then settles
  await expect(page.getByText('Thinking…')).toBeVisible()
  await expect(page.getByText(/Reasoning · \d+ steps/)).toBeVisible({ timeout: 30_000 })
  await expect(page.getByRole('list', { name: 'Reasoning steps' })).toContainText('Stopped for human approval')
  const diagram = page.getByRole('figure', { name: 'Architecture diagram' })
  await expect(diagram.getByRole('button', { name: /Internal load balancer/ })).toBeVisible()
  await expect(diagram.locator('img[src="/aws-icons/ecs_service.svg"]')).toBeVisible()
  // the accessible alternative lists every component
  await expect(page.getByRole('table', { name: /Every component/ })).toContainText('Amazon Elastic Container Service')
  // why: every requirement with its origin, and the ways to run it, weighed by the reader
  const requirements = page.getByRole('region', { name: 'Requirements' })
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

  // honest labelling of the architecture plan mode
  await expect(
    page.getByText(/Deterministic plan for the .* archetype|A sketch, not something CloudPilot can deploy/)
  ).toBeVisible()
  await diagram.getByRole('button', { name: /Internal load balancer/ }).click()
  await expect(page.getByText('Why the Architect chose it')).toBeVisible()
  await page.keyboard.press('Escape')
  await expect(page.getByRole('dialog')).toHaveCount(0) // closed, incl. its exit animation
  await page.getByRole('button', { name: 'About the Architect agent' }).first().click()
  await expect(page.getByRole('dialog')).toContainText('Writes infrastructure code')
  await page.keyboard.press('Escape')
  // wait for the exit animation: axe measures contrast through a fading backdrop otherwise
  await expect(page.getByRole('dialog')).toHaveCount(0)
  await expectAccessible(page, 'architecture')
  const desktop = page.viewportSize()
  await page.setViewportSize({ width: 390, height: 844 })
  expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(0)
  if (desktop) await page.setViewportSize(desktop)
  await page.emulateMedia({ colorScheme: 'dark' })
  await expectAccessible(page, 'architecture-black')
})

test('a blocked analysis asks a question and the answer unblocks it', async ({ page }) => {
  await signIn(page, 'owner')
  await openDemoProject(page)
  await openRepository(page, 'e2e/sqlite-notes')
  await page.getByRole('button', { name: 'Analyze this commit' }).click()
  await expect(page.getByText(/needs your input/)).toBeVisible({ timeout: 60_000 })
  await expect(page.getByText('REQUIRES_LOCAL_ONLY_RESOURCE')).toBeVisible()
  await expectAccessible(page, 'blocked analysis')

  // the possible answers are choices, not a text box
  await page.getByRole('group', { name: /SQLite/ }).getByRole('radio', { name: /PostgreSQL/ }).check()
  await page.getByRole('button', { name: 'Re-run the analysis with these answers' }).click()
  await expect(page.getByText('Analysis finished.')).toBeVisible({ timeout: 60_000 })
  await expect(page.getByText('SQLITE_PRIMARY_DATABASE').first()).toBeAttached()
})

test('prepare an environment: size, variables, access and price before anything exists in AWS', async ({ page }) => {
  await signIn(page, 'owner')
  await openDemoProject(page)
  await page.getByRole('navigation', { name: 'Project' }).getByRole('link', { name: 'Environments' }).click()
  await expect(page.getByRole('heading', { name: 'Create your first environment' })).toBeVisible()
  await expect(page.getByText(/about \$\d+\.\d\d a month to AWS/).first()).toBeVisible()
  await expectAccessible(page, 'environments')
  await page.getByRole('button', { name: 'Create environment' }).click()
  await expect(page.getByRole('heading', { name: 'dev', exact: true })).toBeVisible()
  await expectAccessible(page, 'environment')

  await page.getByRole('tab', { name: 'Variables and secrets' }).click()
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
  await page.getByRole('button', { name: 'Save settings' }).click()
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
  await page.getByRole('button', { name: /Propose (an )?architecture/ }).click()
  const diagram = page.getByRole('figure', { name: 'Architecture diagram' })
  for (const part of ['Static site', 'Background worker', 'ElastiCache'])
    await expect(diagram.getByRole('button', { name: new RegExp(part) })).toBeVisible({ timeout: 30_000 })
  await expect(page.getByText(/Reasoning · \d+ steps/)).toBeVisible({ timeout: 30_000 })
  await expectAccessible(page, 'several services')

  // each part can have its own size, and the price follows
  await page.goto('/dashboard')
  await openDemoProject(page)
  await page.getByRole('navigation', { name: 'Project' }).getByRole('link', { name: 'Environments' }).click()
  await page.getByRole('main').getByRole('link', { name: /dev/ }).first().click()
  // new code has nothing to follow before a person approved a first design here
  await page.getByRole('tab', { name: 'New code' }).click()
  await expect(page.getByText('Deploy this environment once first')).toBeVisible()
  await page.getByRole('tab', { name: 'Size and access' }).click()
  await page.getByRole('button', { name: 'Own size for worker' }).click()
  const size = page.getByRole('group', { name: 'Size of worker' })
  await size.getByLabel('Processor of one copy').selectOption({ label: '1 vCPU' })
  await expect(page.getByRole('heading', { name: 'Cache' })).toBeVisible()
  await expectAccessible(page, 'services')
  await page.getByRole('button', { name: 'Save settings' }).click()
  await page.reload()
  await expect(size.getByLabel('Processor of one copy')).toHaveValue('1024')
  await page.getByRole('button', { name: 'Use the shared size for worker' }).click()
  await page.getByRole('button', { name: 'Save settings' }).click()
  await page.reload()
  await expect(page.getByRole('button', { name: 'Own size for worker' })).toBeVisible()
})

test('a developer can analyze but cannot connect repositories', async ({ page }) => {
  await signIn(page, 'member')
  await openDemoProject(page)
  await page.getByLabel('GitHub repository URL').fill('https://github.com/e2e/static-site')
  await page.getByRole('button', { name: 'Connect' }).click()
  await expect(page.getByRole('main').getByRole('alert')).toContainText('may not connect accounts or repositories')
})

test('another tenant’s project is not found, not forbidden', async ({ page }) => {
  await signIn(page, 'owner')
  await page.goto('/projects/00000000-0000-4000-8000-000000000000')
  await expect(page.getByRole('main').getByRole('alert')).toContainText('Not found')
})

test('the plan limit is explained when creating one project too many', async ({ page }) => {
  await signIn(page, 'owner')
  await page.getByLabel('Project name').fill('Second project')
  await page.getByRole('button', { name: 'Create project' }).click()
  await expect(page.getByRole('main').getByRole('alert')).toContainText('Plan limit')
})

test('the UI says so when the API is unreachable', async ({ page }) => {
  await signIn(page, 'owner')
  await openDemoProject(page)
  await page.route('**/projects/*/repositories', (route) => route.abort('connectionrefused'))
  await page.getByLabel('GitHub repository URL').fill('https://github.com/e2e/static-site')
  await page.getByRole('button', { name: 'Connect' }).click()
  await expect(page.getByRole('main').getByRole('alert')).toContainText('cannot be reached')
})

test('mobile layout has no horizontal scroll @mobile', async ({ page }) => {
  await signIn(page, 'owner')
  await openDemoProject(page)
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)
  expect(overflow).toBeLessThanOrEqual(0)
})

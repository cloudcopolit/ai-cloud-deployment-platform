import { expect, test, type Page, type Route } from '@playwright/test'

import { expectAccessible } from './helpers'

/** The page on which GitLab asks somebody, played by the test (e2e/fake_gitlab.py takes its code). */
async function playGitLab(page: Page, person: string) {
  const ask = async (route: Route, address: string, headers: Record<string, string> = {}) => {
    const asked = new URL(address).searchParams
    const known = ['redirect_uri', 'scope', 'code_challenge'].map((name) => [name, asked.get(name)])
    const code = btoa(JSON.stringify({ ...Object.fromEntries(known), person }))
    const back = new URLSearchParams({ code: code.replaceAll('+', '-').replaceAll('/', '_'), state: asked.get('state') ?? '' })
    await route.fulfill({
      headers: { 'content-type': 'text/html', ...headers },
      body: `<h1>GitLab</h1><p>${asked.get('scope')}</p>
        <a href="${asked.get('redirect_uri')}?${back.toString().replaceAll('&', '&amp;')}">Authorize</a>
        <a href="${asked.get('redirect_uri')}?error=access_denied">Deny</a>`
    })
  }
  // the browser is sent there by the API; Playwright does not see what follows a redirect
  await page.route('**/auth/gitlab/login?*', async (route) => {
    const sent = await route.fetch({ maxRedirects: 0 })
    await ask(route, sent.headers().location ?? '', { 'set-cookie': sent.headers()['set-cookie'] ?? '' })
  })
  await page.route('**/oauth/authorize?*', (route) => ask(route, route.request().url()))
}

async function agree(page: Page, scope: string) {
  await expect(page.getByRole('heading', { name: 'GitLab', exact: true })).toBeVisible()
  await expect(page.getByText(scope, { exact: true })).toBeVisible()
  await page.getByRole('link', { name: 'Authorize' }).click()
}

test('sign in with GitLab, connect a private project, change the rights, and end it', async ({ page }) => {
  await playGitLab(page, 'sara')
  await page.goto('/login')
  await expectAccessible(page, 'sign-in with more than one way')
  await page.getByRole('link', { name: 'Continue with GitLab' }).click()
  await agree(page, 'read_user')
  await expect(page.getByRole('heading', { name: 'Overview' })).toBeVisible()

  await page.getByRole('button', { name: 'New project' }).click()
  await page.getByLabel('Project name').fill(`From GitLab ${Date.now()}`)
  await page.getByRole('button', { name: 'Create project' }).click()

  // without an account only what everybody may read
  const address = page.getByLabel('Repository address')
  await address.fill('http://nowhere')
  await page.getByRole('button', { name: 'Connect', exact: true }).click()
  await expect(page.getByText('Enter the address of a repository')).toBeVisible()
  await expect(page.getByRole('heading', { name: 'Private, at GitLab' })).toBeVisible()
  await expectAccessible(page, 'connecting a repository')

  // somebody who says no is told so, and nothing is connected
  const project = page.url()
  await page.getByRole('button', { name: 'Connect GitLab' }).click()
  await page.getByRole('link', { name: 'Deny' }).click()
  await expect(page.getByText('GitLab was not connected')).toBeVisible()
  await page.goto(project)

  await page.getByRole('button', { name: 'Connect GitLab' }).click()
  await agree(page, 'read_api')
  await expect(page).toHaveURL(project)
  const mine = page.getByRole('list', { name: 'Projects of sara' })
  await expect(mine.getByRole('listitem')).toHaveCount(5)
  await page.getByLabel('Search your GitLab projects').fill('sqlite')
  await expect(mine.getByRole('listitem')).toHaveCount(1)
  await expectAccessible(page, 'projects of a GitLab account')
  await mine.getByRole('button', { name: 'Connect e2e/team/sqlite-notes' }).click()

  await expect(page.getByRole('heading', { name: 'e2e/team/sqlite-notes', level: 1 })).toBeVisible()
  await expect(page.getByRole('link', { name: 'Open on GitLab' })).toBeVisible()
  await page.getByRole('button', { name: 'Analyze this commit' }).click()
  await expect(page.getByRole('heading', { name: 'How we found it' })).toBeVisible({ timeout: 60_000 })

  // more rights, asked for on the page of the team
  await page.getByRole('navigation', { name: 'Main' }).getByRole('link', { name: 'Members and access' }).first().click()
  const accounts = page.getByRole('region', { name: 'GitLab accounts' })
  await expect(accounts.getByText('Reads; one repository')).toBeVisible()
  await expectAccessible(page, 'connected GitLab accounts')
  await accounts.getByText('Allow more or less, or renew it').click()
  await accounts.getByRole('checkbox', { name: /Also show deployments at GitLab/ }).check()
  await accounts.getByRole('button', { name: 'Go to GitLab' }).click()
  await agree(page, 'api')
  await expect(accounts.getByText('Reads, shows deployments and hears of pushes; one repository')).toBeVisible()

  await accounts.getByRole('button', { name: 'Disconnect… sara' }).click()
  await page.getByRole('alertdialog').getByRole('button', { name: 'Disconnect', exact: true }).click()
  await expect(accounts.getByRole('button', { name: 'Connect GitLab' })).toBeVisible()
  await page.goto(project)
  await page.getByRole('main').getByRole('link', { name: 'e2e/team/sqlite-notes', exact: true }).click()
  await page.getByRole('button', { name: 'Read GitLab again' }).click()
  await expect(page.getByText('Connect GitLab again: the connection this repository was read with has ended.')).toBeVisible()
})

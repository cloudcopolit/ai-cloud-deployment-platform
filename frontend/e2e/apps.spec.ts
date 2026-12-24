import { createServer, type Server } from 'node:http'
import type { AddressInfo } from 'node:net'

import { Client, StreamableHTTPClientTransport, UnauthorizedError, type OAuthClientProvider } from '@modelcontextprotocol/client'
import { expect, test, type Page } from '@playwright/test'

import { API, expectAccessible, signInAsNew } from './helpers'

/** An assistant on the person's computer, made of the official client of the protocol. */
class Assistant implements OAuthClientProvider {
  private kept: { client?: object; tokens?: object; verifier?: string } = {}
  private server: Server | undefined
  private came: ((params: URLSearchParams) => void) | undefined
  asksAt: URL | undefined
  redirectUrl = ''

  async listen() {
    this.server = createServer((request, response) => {
      const { searchParams } = new URL(request.url ?? '/', 'http://localhost')
      response.end('You can close this page.')
      if (searchParams.size) this.came?.(searchParams)
    })
    await new Promise<void>((ready) => this.server?.listen(0, '127.0.0.1', ready))
    this.redirectUrl = `http://127.0.0.1:${(this.server.address() as AddressInfo).port}/callback`
  }

  close() {
    this.server?.close()
  }

  /** What the browser brings back. */
  answer() {
    return new Promise<URLSearchParams>((resolve) => (this.came = resolve))
  }

  get clientMetadata() {
    return { client_name: 'Test Assistant', redirect_uris: [this.redirectUrl], token_endpoint_auth_method: 'none' }
  }
  clientInformation = () => this.kept.client as never
  saveClientInformation = (client: object) => void (this.kept.client = client)
  tokens = () => this.kept.tokens as never
  saveTokens = (tokens: object) => void (this.kept.tokens = tokens)
  codeVerifier = () => this.kept.verifier ?? ''
  saveCodeVerifier = (verifier: string) => void (this.kept.verifier = verifier)
  redirectToAuthorization = (address: URL) => void (this.asksAt = address)
}

/** With the newest revision of the protocol, or as clients from before it do. */
async function connect(assistant: Assistant, mode: 'legacy' | { pin: string } = 'legacy') {
  const transport = new StreamableHTTPClientTransport(new URL(`${API}/mcp`), { authProvider: assistant })
  const client = new Client({ name: 'test-assistant', version: '1.0.0' }, { versionNegotiation: { mode } })
  try {
    await client.connect(transport)
    return { client, transport, asks: false }
  } catch (error) {
    if (!(error instanceof UnauthorizedError)) throw error
    return { client, transport, asks: true }
  }
}

const text = (result: Awaited<ReturnType<Client['callTool']>>) => (result.content as { text: string }[])[0].text

async function allow(page: Page, assistant: Assistant) {
  const answer = assistant.answer()
  await page.getByRole('button', { name: 'Allow', exact: true }).click()
  return answer
}

test('an assistant connects through a page of consent, looks, and may do no more', async ({ page }) => {
  const assistant = new Assistant()
  await assistant.listen()
  const newest = { pin: '2026-07-28' }
  const first = await connect(assistant, newest)
  expect(first.asks).toBe(true)

  // somebody who is not signed in yet does that first, and comes back to the question
  await page.goto(String(assistant.asksAt))
  await expect(page.getByRole('heading', { name: 'An app wants to connect' })).toBeVisible()
  await expect(page).toHaveURL(/\/connect-app$/)
  await signInAsNew(page, 'Nour Adel')
  await page.goto('/connect-app')
  await expect(page.getByRole('heading', { name: 'Let Test Assistant into CloudPilot?' })).toBeVisible()
  await expect(page.getByText('Nobody has checked that.')).toBeVisible()
  await expect(page.getByText('To a program on this computer')).toBeVisible()
  await expect(page.getByLabel('Suggest changes')).not.toBeChecked()
  await expectAccessible(page, 'consent for an app')
  await first.transport.finishAuth(await allow(page, assistant))

  const { client, asks } = await connect(assistant, newest)
  expect(asks).toBe(false)
  expect((await client.listTools()).tools.map((tool) => tool.name)).toContain('make_plan')
  expect(text(await client.callTool({ name: 'list_environments', arguments: {} }))).toContain('"environments":[]')
  const found = await client.callTool({ name: 'search_guide', arguments: { question: 'connect an AWS account' } })
  expect(text(found)).toContain('aws#')

  // the person sees it among the assistants of the team, and ends it
  await page.goto('/dashboard')
  await page.getByRole('navigation', { name: 'Main' }).getByRole('link', { name: 'Members and access' }).click()
  await page.getByRole('tab', { name: 'Assistant' }).click()
  const panel = page.getByRole('region', { name: 'Assistants you already use' })
  await expect(panel.getByText('Test Assistant').first()).toBeVisible()
  await expect(panel.getByText('Look', { exact: true })).toBeVisible()
  await expectAccessible(page, 'connected assistants')
  await panel.getByRole('button', { name: 'Disconnect… Test Assistant' }).click()
  await page.getByRole('alertdialog').getByRole('button', { name: 'Disconnect', exact: true }).click()
  // while the question is open nothing behind it can be found, so it has to be gone first
  await expect(page.getByRole('alertdialog')).toHaveCount(0)
  await expect(panel.getByRole('button', { name: 'Disconnect… Test Assistant' })).toHaveCount(0)
  await expect(client.callTool({ name: 'list_environments', arguments: {} })).rejects.toThrow()
  assistant.close()
})

test('an assistant that wants to suggest changes asks for that by itself', async ({ page }) => {
  await signInAsNew(page, 'Laila Omar')
  const assistant = new Assistant()
  await assistant.listen()
  const first = await connect(assistant)
  await page.goto(String(assistant.asksAt))
  await first.transport.finishAuth(await allow(page, assistant))
  const { client, transport } = await connect(assistant)

  const wanted = { environment: 'Shop/staging', kind: 'deploy_again', why: 'The last release was cut off' }
  assistant.asksAt = undefined
  await expect(client.callTool({ name: 'make_plan', arguments: wanted })).rejects.toThrow()
  const again = String(assistant.asksAt)
  expect(new URL(again).searchParams.get('scope')).toContain('propose')
  await page.goto(again)
  await expect(page.getByLabel('Suggest changes')).toBeChecked()
  await transport.finishAuth(await allow(page, assistant))
  // now it may, and only the environment is missing
  expect(text(await client.callTool({ name: 'make_plan', arguments: wanted }))).toContain('There is no environment')
  assistant.close()
})

test('a person who does not want it sends the app away', async ({ page }) => {
  await signInAsNew(page, 'Omar Samir')
  const assistant = new Assistant()
  await assistant.listen()
  await connect(assistant)
  await page.goto(String(assistant.asksAt))
  const answer = assistant.answer()
  await page.getByRole('button', { name: 'Do not allow' }).click()
  expect((await answer).get('error')).toBe('access_denied')
  assistant.close()
  await page.goto('/connect-app')
  await expect(page.getByText('No app asked for anything')).toBeVisible()
})

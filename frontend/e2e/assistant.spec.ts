import { expect, test } from '@playwright/test'

import { expectAccessible, signIn } from './helpers'

// this stack has no language model: the answer is the one that rules give, on the same way
test('ask something, close the page, come back, and delete it', async ({ page }) => {
  await signIn(page, 'owner')
  const ask = page.getByRole('button', { name: 'Ask', exact: true })
  await ask.click()
  const panel = page.getByRole('region', { name: 'Ask', exact: true })
  const settings = panel.getByRole('link', { name: 'See what it does' })
  const question = panel.getByLabel(/^About/)
  await expect(settings.or(question)).toBeVisible()
  // off until somebody decides it; a second run of this test finds it on
  if (await settings.isVisible()) {
    await settings.click()
    await expect(page).toHaveURL(/tab=assistant/)
    const allow = page.getByRole('checkbox', { name: /may ask the assistant/ })
    await expect(allow).not.toBeChecked()
    await expectAccessible(page, 'assistant of a team')
    await allow.click()
    await expect(allow).toBeChecked()
  }

  await question.fill('How do I add my own domain?')
  await page.keyboard.press('Enter')
  await expect(panel.getByRole('heading', { name: 'How do I add my own domain?' })).toBeVisible()
  await expect(panel.getByText('Looked at the overview')).toBeVisible()
  await expect(panel.getByText('Written by rules, not by a language model.')).toBeVisible({ timeout: 30_000 })
  await expect(panel.getByRole('link', { name: /^Guide: / }).first()).toHaveAttribute('href', /^\/guide\/\w+#/)
  await expectAccessible(page, 'an answer')

  await page.keyboard.press('Escape')
  await expect(panel).toBeHidden()
  await expect(ask).toBeFocused()
  await page.reload()
  await ask.click()
  await expect(panel.getByRole('heading', { name: 'How do I add my own domain?' })).toBeVisible()
  await panel.getByRole('button', { name: 'Delete…' }).click()
  await page.getByRole('alertdialog').getByRole('button', { name: 'Delete the conversation' }).click()
  await expect(panel.getByText('It changes nothing')).toBeVisible()
})

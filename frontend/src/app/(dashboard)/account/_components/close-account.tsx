'use client'

import { z } from 'zod'

import { ConfirmAction } from '@/components/app/confirm-action'
import { Button } from '@/components/ui/button'
import { apiFetch } from '@/lib/api/client'
import { loadPage } from '@/lib/load-page'

/** Cannot be taken back, so it asks for words and not for a click. */
export function CloseAccount() {
  async function close() {
    const result = await apiFetch('/auth/me', z.null(), { method: 'DELETE' })
    if (!result.ok) return result.message
    loadPage('/')
  }
  return (
    <ConfirmAction
      strength="type"
      phrase="close my account"
      title="Close your account?"
      consequences={
        <p>
          Your name, address and picture are deleted, you leave every team, and your tokens stop working. This cannot be undone.
          What runs in your AWS account or on your servers is not touched.
        </p>
      }
      cancel="Keep my account"
      confirm="Close my account"
      working="Closing…"
      onConfirm={close}
    >
      <Button variant="destructive">Close my account…</Button>
    </ConfirmAction>
  )
}

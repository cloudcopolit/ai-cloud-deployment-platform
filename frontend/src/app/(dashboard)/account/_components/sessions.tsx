'use client'

import { z } from 'zod'

import { ConfirmAction } from '@/components/app/confirm-action'
import { Button } from '@/components/ui/button'
import { apiFetch } from '@/lib/api/client'
import { loadPage } from '@/lib/load-page'

export function SignOutEverywhere() {
  async function end() {
    const result = await apiFetch('/auth/logout-everywhere', z.null(), {
      method: 'POST'
    })
    if (!result.ok) return result.message
    loadPage('/login')
  }
  return (
    <ConfirmAction
      strength="ask"
      title="Sign out everywhere?"
      consequences={
        <p>
          Every browser that is signed in as you has to sign in again, this one too. API tokens keep working; revoke them on the
          page of the team.
        </p>
      }
      cancel="Stay signed in"
      confirm="Sign out everywhere"
      working="Signing out…"
      onConfirm={end}
    >
      <Button variant="outline">Sign out everywhere…</Button>
    </ConfirmAction>
  )
}

'use client'

import { useState } from 'react'
import { Eye } from 'lucide-react'
import { z } from 'zod'

import { Time } from '@/components/app/time'
import { Button } from '@/components/ui/button'
import { apiFetch } from '@/lib/api/client'
import { loadPage } from '@/lib/load-page'

/** On every page while somebody of CloudPilot looks at a customer's team. */
export function VisitLine({ team, until }: { team: string; until: string }) {
  const [busy, setBusy] = useState(false)

  async function leave() {
    setBusy(true)
    await apiFetch('/support/leave', z.unknown(), { method: 'POST' })
    loadPage('/support')
  }

  return (
    <div
      role="status"
      className="flex flex-wrap items-center justify-center gap-x-4 gap-y-1 bg-foreground px-4 py-2 text-sm text-background print:hidden"
    >
      <span className="inline-flex items-center gap-2">
        <Eye className="size-4 shrink-0" aria-hidden />
        You look at {team} as CloudPilot’s support, until <Time at={until} show="exact" />. You cannot change anything.
      </span>
      <Button size="sm" variant="secondary" disabled={busy} onClick={() => void leave()}>
        End the visit
      </Button>
    </div>
  )
}

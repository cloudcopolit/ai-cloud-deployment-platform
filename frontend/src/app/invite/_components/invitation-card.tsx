'use client'

import Link from 'next/link'
import { useRouter } from 'next/navigation'
import { useEffect, useState } from 'react'

import { ErrorState, Notice } from '@/components/app/states'
import { Button, buttonVariants } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'
import { apiFetch } from '@/lib/api/client'
import type { ApiFailure } from '@/lib/api/result'
import { InvitationPreviewSchema, JoinedTeamSchema, type InvitationPreview } from '@/lib/api/schemas'
import { forgetInvitation, rememberedInvitation, rememberInvitation } from '@/lib/invitation'
import { ROLE_TEXT } from '@/lib/permissions'

type State =
  | { step: 'reading' }
  | { step: 'none' }
  | { step: 'sign-in' }
  | { step: 'failed'; failure: ApiFailure }
  | { step: 'open'; key: string; invitation: InvitationPreview }

/** The key out of the address, which is then cleaned so it does not stay in the history. */
function takeKey(): string | null {
  const key = window.location.hash.slice(1)
  if (!key) return rememberedInvitation()
  rememberInvitation(key)
  window.history.replaceState(null, '', window.location.pathname)
  return key
}

export function InvitationCard({ signedIn }: { signedIn: boolean }) {
  const router = useRouter()
  const [state, setState] = useState<State>({ step: 'reading' })
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    let gone = false
    async function open(): Promise<State> {
      const key = takeKey()
      if (!key) return { step: 'none' }
      if (!signedIn) return { step: 'sign-in' }
      const result = await apiFetch('/invitations/preview', InvitationPreviewSchema, { method: 'POST', body: { key } })
      if (!result.ok) {
        forgetInvitation()
        return { step: 'failed', failure: result }
      }
      return { step: 'open', key, invitation: result.data }
    }
    void open().then((next) => {
      if (!gone) setState(next)
    })
    return () => {
      gone = true
    }
  }, [signedIn])

  async function accept(key: string) {
    setBusy(true)
    const result = await apiFetch('/invitations/accept', JoinedTeamSchema, { method: 'POST', body: { key } })
    setBusy(false)
    if (!result.ok) return setState({ step: 'failed', failure: result })
    forgetInvitation()
    router.push(`/team/${result.data.team_id}`)
  }

  if (state.step === 'reading') return <Skeleton className="h-56 w-full rounded-2xl" />
  if (state.step === 'failed') return <ErrorState failure={state.failure} />
  if (state.step === 'none')
    return (
      <Notice tone="warning" title="This link holds no invitation">
        Open the whole link you were sent, or ask for a new one.
      </Notice>
    )
  if (state.step === 'sign-in')
    return (
      <section className="space-y-4 rounded-2xl border bg-card p-6">
        <h1 className="font-display text-xl font-semibold">You are invited to a team</h1>
        <p className="text-sm text-muted-foreground">Sign in as the person who was invited to see it.</p>
        <Link href="/login?next=/invite" className={buttonVariants({ size: 'lg' })}>
          Sign in
        </Link>
      </section>
    )
  const { invitation: i, key } = state
  return (
    <section className="space-y-4 rounded-2xl border bg-card p-6">
      <h1 className="font-display text-xl font-semibold">Join {i.team_name}</h1>
      <p className="text-sm">
        {i.invited_by ?? 'Somebody'} invites {i.person} as <strong>{ROLE_TEXT[i.role].label}</strong>.{' '}
        <span className="text-muted-foreground">{ROLE_TEXT[i.role].text}</span>
      </p>
      {i.is_you ? (
        <Button type="button" size="lg" disabled={busy} onClick={() => void accept(key)}>
          {busy ? 'Joining…' : 'Join the team'}
        </Button>
      ) : (
        <Notice tone="warning" title="You are signed in as somebody else">
          This invitation is only for {i.person}. Sign out and sign in as that person, or ask for an invitation of your
          own.
        </Notice>
      )}
    </section>
  )
}

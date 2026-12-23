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
import { useText } from '#text'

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
  const t = useText()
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

  if (state.step === 'reading') return <Skeleton className="h-56 w-full rounded-xl" />
  const heading = <h1 className="sr-only">{t('Invitation')}</h1>
  if (state.step === 'failed')
    return (
      <>
        {heading}
        <ErrorState failure={state.failure} />
      </>
    )
  if (state.step === 'none')
    return (
      <>
        {heading}
        <Notice tone="warning" title={t('This link holds no invitation')}>
          {t('Open the whole link you were sent, or ask for a new one.')}
        </Notice>
      </>
    )
  if (state.step === 'sign-in')
    return (
      <section className="space-y-4 rounded-xl border p-5 sm:p-6">
        <h1 className="font-brand text-3xl font-semibold">{t('You are invited to a team')}</h1>
        <p className="text-sm text-muted-foreground">{t('Sign in as the person who was invited to see it.')}</p>
        <Link href={t.to('/login?next=/invite')} className={buttonVariants({ size: 'lg' })}>
          {t('Sign in')}
        </Link>
      </section>
    )
  const { invitation: i, key } = state
  return (
    <section className="space-y-4 rounded-xl border p-5 sm:p-6">
      <h1 className="font-brand text-3xl font-semibold">{t.rich('Join {team}', { team: <bdi>{i.team_name}</bdi> })}</h1>
      <p className="text-sm">
        {t.rich('{inviter} invites {person} as {role}.', {
          inviter: <bdi>{i.invited_by ?? t('Somebody')}</bdi>,
          person: <bdi>{i.person}</bdi>,
          role: <strong>{t(ROLE_TEXT[i.role].label)}</strong>
        })}{' '}
        <span className="text-muted-foreground">{t(ROLE_TEXT[i.role].text)}</span>
      </p>
      {i.client ? (
        <p className="text-sm">
          {t.rich('You will see the projects of {client} and nothing else of the team.', { client: <bdi>{i.client}</bdi> })}
        </p>
      ) : null}
      {i.is_you ? (
        <Button type="button" size="lg" disabled={busy} onClick={() => void accept(key)}>
          {busy ? t('Joining…') : t('Join the team')}
        </Button>
      ) : (
        <Notice tone="warning" title={t('You are signed in as somebody else')}>
          {t.rich(
            'This invitation is only for {person}. Sign out and sign in as that person, or ask for an invitation of your own.',
            {
              person: <bdi>{i.person}</bdi>
            }
          )}
        </Notice>
      )}
    </section>
  )
}

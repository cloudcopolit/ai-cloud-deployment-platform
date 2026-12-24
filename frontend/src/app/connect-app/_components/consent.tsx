'use client'

import Link from 'next/link'
import { useEffect, useState } from 'react'

import { CheckboxField, Field } from '@/components/app/field'
import { ErrorState, Notice } from '@/components/app/states'
import { Button, buttonVariants } from '@/components/ui/button'
import { Select } from '@/components/ui/select'
import { Skeleton } from '@/components/ui/skeleton'
import { apiFetch } from '@/lib/api/client'
import type { ApiFailure } from '@/lib/api/result'
import { AllowedSchema, WishSchema, type Wish } from '@/lib/api/schemas'
import { loadPage } from '@/lib/load-page'
import { readWish, type AskedFor } from './wish'

const KEPT = 'cloudpilot.connect-app'

type State =
  | { step: 'reading' }
  | { step: 'none' }
  | { step: 'sign-in' }
  | { step: 'failed'; failure: ApiFailure }
  | { step: 'open'; asked: AskedFor; wish: Wish }

/** Out of the address, or what was kept while the person signed in. */
function takeSearch(): string {
  const { search, pathname } = window.location
  try {
    if (search) window.sessionStorage.setItem(KEPT, search)
    window.history.replaceState(null, '', pathname)
    return search || (window.sessionStorage.getItem(KEPT) ?? '')
  } catch {
    return search
  }
}

function forget() {
  try {
    window.sessionStorage.removeItem(KEPT)
  } catch {
    // nothing was kept
  }
}

export function Consent({ person }: { person: string | null }) {
  const [state, setState] = useState<State>({ step: 'reading' })

  useEffect(() => {
    let gone = false
    async function open(): Promise<State> {
      const asked = readWish(takeSearch())
      if (!asked) return { step: 'none' }
      if (!person) return { step: 'sign-in' }
      const answer = await apiFetch('/oauth/wish', WishSchema, { method: 'POST', body: asked })
      return answer.ok ? { step: 'open', asked, wish: answer.data } : { step: 'failed', failure: answer }
    }
    void open().then((next) => {
      if (!gone) setState(next)
    })
    return () => {
      gone = true
    }
  }, [person])

  if (state.step === 'reading') return <Skeleton className="h-96 w-full rounded-xl" />
  if (state.step === 'none')
    return (
      <>
        <h1 className="font-brand text-3xl leading-none font-semibold">Connect an app</h1>
        <Notice tone="warning" title="No app asked for anything">
          This page opens from the app you want to connect. The{' '}
          <Link href="/guide/apps" className="text-foreground underline underline-offset-4">
            guide
          </Link>{' '}
          says how to begin.
        </Notice>
      </>
    )
  if (state.step === 'failed')
    return (
      <>
        <h1 className="font-brand text-3xl leading-none font-semibold">Connect an app</h1>
        <ErrorState failure={state.failure} />
      </>
    )
  if (state.step === 'sign-in')
    return (
      <section className="space-y-4 rounded-xl border p-5 sm:p-6">
        <h1 className="font-brand text-3xl leading-none font-semibold">An app wants to connect</h1>
        <p className="text-muted-foreground">Sign in first. Then you see which app it is and what it asks for.</p>
        <Link href="/login?next=/connect-app" className={buttonVariants({ size: 'lg' })}>
          Sign in
        </Link>
      </section>
    )
  return <Decide person={person ?? ''} asked={state.asked} wish={state.wish} />
}

function Decide({ person, asked, wish }: { person: string; asked: AskedFor; wish: Wish }) {
  const [teamId, setTeamId] = useState((wish.teams.find((one) => one.apps || one.may_allow) ?? wish.teams[0])?.id ?? '')
  const [propose, setPropose] = useState(wish.scopes.includes('propose'))
  const [busy, setBusy] = useState(false)
  const [failure, setFailure] = useState<ApiFailure | null>(null)
  const team = wish.teams.find((one) => one.id === teamId)
  const here = wish.goes_to === 'this computer'

  async function allow() {
    setBusy(true)
    setFailure(null)
    const body = { wish: asked, team_id: teamId, scopes: propose ? ['read', 'propose'] : ['read'] }
    const answer = await apiFetch('/oauth/allow', AllowedSchema, { method: 'POST', body })
    if (!answer.ok) {
      setBusy(false)
      return setFailure(answer)
    }
    forget()
    loadPage(answer.data.address)
  }

  return (
    <section className="space-y-6 rounded-xl border bg-card p-5 sm:p-6">
      <div className="space-y-2">
        <h1 className="font-brand text-3xl leading-tight font-semibold break-words">Let {wish.name} into CloudPilot?</h1>
        <p className="text-sm text-muted-foreground">You are signed in as {person}.</p>
      </div>
      <dl className="space-y-3 border-y py-4 text-sm">
        <div>
          <dt className="text-xs text-muted-foreground">Who it is</dt>
          <dd>
            {wish.host ? (
              <>
                <span className="font-medium">{wish.host}</span> says that this is {wish.name}.
              </>
            ) : (
              <>It calls itself {wish.name}. Nobody has checked that.</>
            )}
          </dd>
        </div>
        <div>
          <dt className="text-xs text-muted-foreground">Where its key goes</dt>
          <dd>
            <span className="font-medium">{here ? 'To a program on this computer' : wish.goes_to}</span>
            {here ? '. Go on only if you started this yourself, a moment ago.' : null}
          </dd>
        </div>
      </dl>
      {wish.teams.length > 1 ? (
        <Field label="For which team">
          {(control) => (
            <Select {...control} value={teamId} onChange={(event) => setTeamId(event.target.value)}>
              {wish.teams.map((one) => (
                <option key={one.id} value={one.id}>
                  {one.name}
                </option>
              ))}
            </Select>
          )}
        </Field>
      ) : (
        <p className="text-sm">
          For the team <span className="font-medium">{team?.name}</span>.
        </p>
      )}
      <fieldset className="space-y-3">
        <legend className="mb-2 text-sm font-medium">What it may do</legend>
        <CheckboxField checked disabled readOnly>
          Look at what you can see
          <span className="block text-xs text-muted-foreground">
            Environments, deployments, metrics and alerts. Lines of logs only where an admin allowed that a language model reads
            them. Never values of variables.
          </span>
        </CheckboxField>
        <CheckboxField checked={propose} onChange={(event) => setPropose(event.target.checked)}>
          Suggest changes
          <span className="block text-xs text-muted-foreground">
            It can save settings and make a plan. Nothing that runs changes until a person approves the plan here.
          </span>
        </CheckboxField>
      </fieldset>
      <p className="text-sm text-muted-foreground">
        What it reads goes to the app and to the language model behind it. You can end this at any time, on the page of your team.
      </p>
      {team && !team.apps ? (
        <Notice title={`Apps are off for ${team.name}`}>
          {team.may_allow
            ? 'If you allow this one, its other members may connect apps as well.'
            : 'An admin or owner of the team has to allow them first.'}
        </Notice>
      ) : null}
      {failure ? <ErrorState failure={failure} /> : null}
      <div className="flex flex-wrap gap-3">
        <Button size="lg" disabled={busy || !team || !(team.apps || team.may_allow)} onClick={() => void allow()}>
          {busy ? 'One moment…' : 'Allow'}
        </Button>
        <Button
          size="lg"
          variant="outline"
          disabled={busy}
          onClick={() => {
            forget()
            loadPage(wish.refused)
          }}
        >
          Do not allow
        </Button>
      </div>
    </section>
  )
}

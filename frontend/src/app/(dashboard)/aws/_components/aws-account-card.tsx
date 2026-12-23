'use client'

import { useRouter } from 'next/navigation'
import { useCallback, useState } from 'react'
import { Check, Download, ExternalLink, Loader2, X } from 'lucide-react'

import { CopyButton } from '@/components/app/copy-button'
import { Disclosure } from '@/components/app/disclosure'
import { OnlyFor } from '@/components/app/only-for'
import { ErrorState, Notice } from '@/components/app/states'
import { StatusBadge } from '@/components/app/status-badge'
import { Time } from '@/components/app/time'
import { Button } from '@/components/ui/button'
import { apiFetch } from '@/lib/api/client'
import type { ApiFailure } from '@/lib/api/result'
import { AwsAccountSchema, OnboardingSchema, type AwsAccount, type Onboarding } from '@/lib/api/schemas'
import type { Tone } from '@/lib/deployments/status'
import { usePoll } from '@/lib/use-poll'

const STATUS: Record<string, { label: string; tone: Tone }> = {
  ACTIVE: { label: 'Connected', tone: 'ok' },
  PENDING_VERIFICATION: { label: 'Waits for you in AWS', tone: 'warn' },
  VERIFICATION_FAILED: { label: 'The check did not work', tone: 'bad' },
  DISCONNECTED: { label: 'Disconnected', tone: 'muted' }
}

function CopyValue({ label, value }: { label: string; value: string }) {
  return (
    <div className="min-w-0">
      <dt className="text-xs text-muted-foreground">{label}</dt>
      <dd className="flex items-start gap-1">
        <code dir="ltr" className="min-w-0 py-1 font-mono text-xs break-all">
          {value}
        </code>
        <CopyButton text={value} what={label.toLowerCase()} />
      </dd>
    </div>
  )
}

function Evidence({ ok, children }: { ok: boolean | null; children: React.ReactNode }) {
  return (
    <li className="flex items-start gap-2 text-sm">
      {ok ? (
        <Check className="mt-0.5 size-4 shrink-0 text-success" aria-hidden />
      ) : (
        <X className="mt-0.5 size-4 shrink-0 text-destructive" aria-hidden />
      )}
      <span>
        <span className="sr-only">{ok ? 'Passed: ' : 'Not passed: '}</span>
        {children}
      </span>
    </li>
  )
}

/** One connected AWS account: onboarding template, then a real STS verification. */
export function AwsAccountCard({
  account: initial,
  client,
  canAdmin
}: {
  account: AwsAccount
  client: string | null
  canAdmin: boolean
}) {
  const router = useRouter()
  const [account, setAccount] = useState(initial)
  const [onboarding, setOnboarding] = useState<Onboarding | null>(null)
  const [busy, setBusy] = useState<'template' | 'verify' | null>(null)
  const [failure, setFailure] = useState<ApiFailure | null>(null)
  // the person went to AWS to create the stack: keep asking until the role answers
  const [waiting, setWaiting] = useState(false)
  const status = STATUS[account.status] ?? { label: account.status, tone: 'muted' as const }

  const checkAgain = useCallback(
    async (signal: AbortSignal) => {
      const res = await apiFetch(`/aws-accounts/${account.id}/verify`, AwsAccountSchema, { method: 'POST', signal })
      if (!res.ok) return { done: res.status === 429, changed: false }
      setAccount(res.data)
      const active = res.data.status === 'ACTIVE'
      if (active) {
        setWaiting(false)
        router.refresh()
      }
      return { done: active, changed: false }
    },
    [account.id, router]
  )
  usePoll(checkAgain, { enabled: waiting, intervalMs: 20_000, maxMs: 45_000 })

  async function setup(): Promise<Onboarding | null> {
    if (onboarding) return onboarding
    setBusy('template')
    setFailure(null)
    const res = await apiFetch(`/aws-accounts/${account.id}/onboarding`, OnboardingSchema)
    setBusy(null)
    if (!res.ok) {
      setFailure(res)
      return null
    }
    setOnboarding(res.data)
    return res.data
  }

  async function openAws() {
    // opened before the request: browsers block windows that a click did not open
    const tab = window.open('about:blank', '_blank')
    const data = await setup()
    if (data?.quick_create_url && tab) {
      tab.opener = null
      tab.location.href = data.quick_create_url
      setWaiting(true)
    } else {
      tab?.close()
    }
  }

  async function download() {
    const data = await setup()
    if (!data) return
    const url = URL.createObjectURL(new Blob([data.template], { type: 'application/json' }))
    const a = document.createElement('a')
    a.href = url
    a.download = 'cloudpilot-onboarding.json'
    a.click()
    URL.revokeObjectURL(url)
  }

  async function verify() {
    setBusy('verify')
    setFailure(null)
    const res = await apiFetch(`/aws-accounts/${account.id}/verify`, AwsAccountSchema, { method: 'POST' })
    setBusy(null)
    if (!res.ok) return setFailure(res)
    setAccount(res.data)
    router.refresh()
  }

  return (
    <li className="space-y-4 rounded-xl border bg-card p-4 sm:p-5" aria-label={`AWS account ${account.aws_account_id}`}>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h3 className="text-base font-semibold tabular-nums">{account.aws_account_id}</h3>
          <p className="text-sm text-muted-foreground">
            {account.default_region}
            {account.last_verified_at ? (
              <>
                , checked <Time at={account.last_verified_at} />
              </>
            ) : null}
          </p>
          <OnlyFor client={client} />
        </div>
        <StatusBadge label={status.label} tone={status.tone} />
      </div>

      <dl className="grid gap-3 sm:grid-cols-2">
        <CopyValue label="External ID, which is not a secret" value={account.external_id} />
        {account.role_arn ? <CopyValue label="Role we work with" value={account.role_arn} /> : null}
        {account.state_bucket ? <CopyValue label="Bucket for plans, in your account" value={account.state_bucket} /> : null}
        {account.onboarding_stack ? <CopyValue label="CloudFormation stack" value={account.onboarding_stack} /> : null}
      </dl>

      {account.status !== 'ACTIVE' ? (
        <Notice title="One stack, with four things in it">
          The role, a limit on what it may ever do, a private bucket and an image builder. It costs nothing until you deploy. The
          role answers only to CloudPilot with the External ID of this account, and it cannot touch what CloudPilot did not make.
        </Notice>
      ) : null}

      {waiting ? (
        <p role="status" className="flex items-center gap-2 text-sm">
          <Loader2 className="size-4 animate-spin text-info" aria-hidden />
          Press “Create stack” in the AWS window. This page notices when it is ready.
        </p>
      ) : null}

      {account.verification_message ? (
        <ul className="space-y-1.5 rounded-xl border p-4" aria-label="Last verification">
          <Evidence ok={account.status === 'ACTIVE'}>
            We can use the role with the External ID{' '}
            {account.verified_identity_arn ? (
              <code className="break-all font-mono text-xs">{account.verified_identity_arn}</code>
            ) : (
              <span className="text-muted-foreground">({account.verification_message})</span>
            )}
          </Evidence>
          <Evidence ok={account.external_id_enforced}>Nobody can use it without the External ID</Evidence>
          <Evidence ok={account.status === 'ACTIVE'}>The bucket can be reached with the role</Evidence>
        </ul>
      ) : null}

      {failure ? <ErrorState failure={failure} /> : null}

      {canAdmin ? (
        <div className="space-y-3">
          <div className="flex flex-wrap gap-2">
            {account.status !== 'ACTIVE' && onboarding?.quick_create_url !== null ? (
              <Button type="button" onClick={() => void openAws()} disabled={busy !== null}>
                <ExternalLink aria-hidden />
                {busy === 'template' ? 'Preparing…' : 'Create the role in AWS'}
              </Button>
            ) : null}
            <Button
              type="button"
              variant={account.status === 'ACTIVE' ? 'outline' : 'default'}
              onClick={() => void verify()}
              disabled={busy !== null}
            >
              {busy === 'verify' ? 'Asking AWS…' : account.status === 'ACTIVE' ? 'Check again' : 'Check the connection'}
            </Button>
          </div>
          <Disclosure title="Read the template first, or use the command line" onOpen={() => void setup()}>
            <div className="space-y-2">
              <Button type="button" variant="outline" onClick={() => void download()} disabled={busy !== null}>
                <Download className="size-4" aria-hidden />
                Download the template
              </Button>
              {onboarding ? (
                <pre
                  tabIndex={0}
                  aria-label="AWS CLI command"
                  className="overflow-x-auto rounded-lg border bg-muted p-3 font-mono text-xs"
                >
                  {onboarding.cli_command}
                </pre>
              ) : null}
            </div>
          </Disclosure>
        </div>
      ) : (
        <p className="text-xs text-muted-foreground">Only an admin or owner can change this connection.</p>
      )}
    </li>
  )
}

'use client'

import { useRouter } from 'next/navigation'
import { useCallback, useState } from 'react'
import { Check, Copy, Download, ExternalLink, Loader2, ShieldCheck, X } from 'lucide-react'

import { ErrorState } from '@/components/app/states'
import { TechLogo } from '@/components/brand/icons'
import { Button } from '@/components/ui/button'
import { apiFetch } from '@/lib/api/client'
import type { ApiFailure } from '@/lib/api/result'
import { AwsAccountSchema, OnboardingSchema, type AwsAccount, type Onboarding } from '@/lib/api/schemas'
import { formatRelative } from '@/lib/format'
import { usePoll } from '@/lib/use-poll'
import { cn } from '@/lib/utils'

const STATUS: Record<string, { label: string; className: string }> = {
  ACTIVE: { label: 'Verified', className: 'border-success/50 text-success' },
  PENDING_VERIFICATION: { label: 'Waiting for the onboarding stack', className: 'border-warning/60 text-warning' },
  VERIFICATION_FAILED: { label: 'Verification failed', className: 'border-destructive/50 text-destructive' },
  DISCONNECTED: { label: 'Disconnected', className: 'border-border-strong text-muted-foreground' }
}

function CopyValue({ label, value }: { label: string; value: string }) {
  const [copied, setCopied] = useState(false)
  return (
    <div className="min-w-0">
      <dt className="text-xs text-muted-foreground">{label}</dt>
      <dd className="flex items-center gap-1.5">
        <code className="min-w-0 truncate font-mono text-xs">{value}</code>
        <button
          type="button"
          className="shrink-0 rounded p-1 text-muted-foreground hover:bg-muted hover:text-foreground"
          aria-label={`Copy ${label}`}
          onClick={() => {
            void navigator.clipboard?.writeText(value)
            setCopied(true)
            setTimeout(() => setCopied(false), 1500)
          }}
        >
          {copied ? <Check className="size-3.5" aria-hidden /> : <Copy className="size-3.5" aria-hidden />}
        </button>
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
export function AwsAccountCard({ account: initial, canAdmin }: { account: AwsAccount; canAdmin: boolean }) {
  const router = useRouter()
  const [account, setAccount] = useState(initial)
  const [onboarding, setOnboarding] = useState<Onboarding | null>(null)
  const [busy, setBusy] = useState<'template' | 'verify' | null>(null)
  const [failure, setFailure] = useState<ApiFailure | null>(null)
  // the person went to AWS to create the stack: keep asking until the role answers
  const [waiting, setWaiting] = useState(false)
  const status = STATUS[account.status] ?? { label: account.status, className: '' }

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
    <li className="space-y-4 rounded-2xl border bg-card p-5" aria-label={`AWS account ${account.aws_account_id}`}>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex items-center gap-3">
          <span className="grid size-11 place-items-center rounded-xl bg-icon-surface">
            <TechLogo name="aws" label="" className="size-7" />
          </span>
          <div>
            <p className="font-display text-lg font-semibold">Account {account.aws_account_id}</p>
            <p className="text-xs text-muted-foreground">
              {account.default_region} · connected {formatRelative(account.connected_at)}
              {account.last_verified_at ? ` · verified ${formatRelative(account.last_verified_at)}` : ''}
            </p>
          </div>
        </div>
        <span className={cn('rounded-full border px-2.5 py-0.5 text-xs font-medium', status.className)}>
          {status.label}
        </span>
      </div>

      <dl className="grid gap-3 sm:grid-cols-2">
        <CopyValue label="External ID (per account, not a secret)" value={account.external_id} />
        {account.role_arn ? <CopyValue label="Deploy role CloudPilot assumes" value={account.role_arn} /> : null}
        {account.state_bucket ? <CopyValue label="State bucket (in your account)" value={account.state_bucket} /> : null}
        {account.onboarding_stack ? <CopyValue label="CloudFormation stack" value={account.onboarding_stack} /> : null}
      </dl>

      {account.status !== 'ACTIVE' ? (
        <div className="space-y-2 rounded-xl bg-muted/60 p-4 text-sm">
          <p>
            CloudPilot works in your account through a role that you create and can delete at any time. The stack holds
            that role, the limit on what it may ever do, a private bucket and an image builder. It costs nothing until
            you deploy.
          </p>
          <p className="text-muted-foreground">
            The role answers only to CloudPilot with this account&apos;s External ID, and it cannot touch anything
            CloudPilot did not create.
          </p>
        </div>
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
            STS AssumeRole with the External ID{' '}
            {account.verified_identity_arn ? (
              <code className="break-all font-mono text-xs">{account.verified_identity_arn}</code>
            ) : (
              <span className="text-muted-foreground">({account.verification_message})</span>
            )}
          </Evidence>
          <Evidence ok={account.external_id_enforced}>AssumeRole without the External ID is denied</Evidence>
          <Evidence ok={account.status === 'ACTIVE'}>State bucket reachable with the role</Evidence>
        </ul>
      ) : null}

      {failure ? <ErrorState failure={failure} /> : null}

      {canAdmin ? (
        <div className="space-y-3">
          <div className="flex flex-wrap gap-2">
            {account.status !== 'ACTIVE' && onboarding?.quick_create_url !== null ? (
              <Button type="button" size="lg" onClick={() => void openAws()} disabled={busy !== null}>
                <ExternalLink className="size-4" aria-hidden />
                {busy === 'template' ? 'Preparing…' : 'Create the role in AWS'}
              </Button>
            ) : null}
            <Button
              type="button"
              size="lg"
              variant={account.status === 'ACTIVE' ? 'outline' : 'default'}
              onClick={() => void verify()}
              disabled={busy !== null}
            >
              <ShieldCheck className="size-4" aria-hidden />
              {busy === 'verify' ? 'Asking AWS…' : account.status === 'ACTIVE' ? 'Check again' : 'Check the connection'}
            </Button>
          </div>
          <details className="text-sm" onToggle={(event) => event.currentTarget.open && void setup()}>
            <summary className="cursor-pointer text-muted-foreground">
              Read the template first, or use the command line
            </summary>
            <div className="mt-3 space-y-2">
              <Button type="button" variant="outline" onClick={() => void download()} disabled={busy !== null}>
                <Download className="size-4" aria-hidden />
                Download the template
              </Button>
              {onboarding ? (
                <pre
                  tabIndex={0}
                  aria-label="AWS CLI command"
                  className="overflow-x-auto rounded-lg bg-black p-3 font-mono text-xs text-zinc-200 ring-1 ring-white/10"
                >
                  {onboarding.cli_command}
                </pre>
              ) : null}
            </div>
          </details>
        </div>
      ) : (
        <p className="text-xs text-muted-foreground">Only an admin or owner can change this connection.</p>
      )}
    </li>
  )
}

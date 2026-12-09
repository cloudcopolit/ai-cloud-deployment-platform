'use client'

import { useRouter } from 'next/navigation'
import { useId, useState } from 'react'
import { Crosshair } from 'lucide-react'

import { ErrorState } from '@/components/app/states'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { apiFetch } from '@/lib/api/client'
import type { ApiFailure } from '@/lib/api/result'
import { DeploymentSchema, EgressIpSchema, type AwsAccount } from '@/lib/api/schemas'
import { buildCreateDeploymentPayload, environmentLabel, shortDigest } from '@/lib/deployments/helpers'
import { cn } from '@/lib/utils'

const DIGEST = /@sha256:[0-9a-f]{64}$/

export function DeployForm({
  projectId,
  versionId,
  accounts
}: {
  projectId: string
  versionId: string
  accounts: AwsAccount[]
}) {
  const router = useRouter()
  const id = useId()
  const [accountId, setAccountId] = useState(accounts[0]?.id ?? '')
  const [environment, setEnvironment] = useState<'staging' | 'production'>('staging')
  const [confirmDirectProd, setConfirmDirectProd] = useState(false)
  const [image, setImage] = useState('')
  const [cidr, setCidr] = useState('')
  const [isPublic, setIsPublic] = useState(false)
  const [busy, setBusy] = useState(false)
  const [detecting, setDetecting] = useState(false)
  const [failure, setFailure] = useState<ApiFailure | null>(null)
  const imageOk = DIGEST.test(image.trim())
  const selectedAccount = accounts.find((a) => a.id === accountId)
  const prodGateSatisfied = environment === 'staging' || confirmDirectProd

  async function detectIp() {
    setDetecting(true)
    const res = await apiFetch('/network/egress-ip', EgressIpSchema)
    setDetecting(false)
    if (res.ok) setCidr(res.data.cidr)
    else setFailure(res)
  }

  async function submit(event: React.FormEvent) {
    event.preventDefault()
    if (!prodGateSatisfied) return
    setBusy(true)
    setFailure(null)
    const res = await apiFetch(`/projects/${projectId}/deployments`, DeploymentSchema, {
      method: 'POST',
      body: buildCreateDeploymentPayload({
        architectureVersionId: versionId,
        awsAccountId: accountId,
        imageUri: image,
        cidrText: cidr,
        environment,
        isPublic
      })
    })
    if (!res.ok) {
      setBusy(false)
      return setFailure(res)
    }
    router.push(`/projects/${projectId}/deployments/${res.data.id}`)
  }

  return (
    <form onSubmit={submit} className="space-y-4">
      <div className="space-y-1.5">
        <Label htmlFor={`${id}-env`}>Target environment</Label>
        <div role="radiogroup" aria-label="Target environment" className="grid gap-2 sm:grid-cols-2">
          {(['staging', 'production'] as const).map((env) => {
            const active = environment === env
            return (
              <button
                key={env}
                type="button"
                role="radio"
                aria-checked={active}
                onClick={() => {
                  setEnvironment(env)
                  if (env === 'staging') setConfirmDirectProd(false)
                }}
                className={cn(
                  'rounded-lg border p-3 text-left text-sm transition-colors',
                  active
                    ? env === 'production'
                      ? 'border-warning bg-warning/10'
                      : 'border-primary bg-primary/5'
                    : 'border-input bg-background hover:bg-muted/40'
                )}
              >
                <span className="flex items-center justify-between gap-2 font-medium">
                  <span>{env === 'staging' ? 'Staging (recommended)' : 'Production'}</span>
                  <span
                    className={cn(
                      'rounded-full border px-2 py-0.5 font-mono text-[10px] font-semibold',
                      env === 'production'
                        ? 'border-warning/60 text-warning'
                        : 'border-info/50 text-info'
                    )}
                  >
                    {environmentLabel(env)}
                  </span>
                </span>
                <span className="mt-1 block text-xs text-muted-foreground">
                  {env === 'staging'
                    ? 'Validate the immutable digest in staging first, then promote to production.'
                    : 'Direct production deployment. Requires explicit confirmation below.'}
                </span>
              </button>
            )
          })}
        </div>
        <p className="text-xs text-muted-foreground">
          Staging is recommended before production so you can verify health checks and promote the exact same SHA-256
          digest with a fresh production plan and approval.
        </p>
        {environment === 'production' ? (
          <label className="mt-2 flex items-start gap-2 rounded-lg border border-warning/50 bg-warning/5 p-3 text-xs">
            <input
              type="checkbox"
              className="mt-0.5"
              checked={confirmDirectProd}
              onChange={(e) => setConfirmDirectProd(e.target.checked)}
            />
            <span>
              I explicitly choose to create a <strong>PRODUCTION</strong> plan directly instead of deploying to
              staging first.
            </span>
          </label>
        ) : null}
      </div>

      <div className="space-y-1.5">
        <Label htmlFor={`${id}-account`}>AWS account</Label>
        <select
          id={`${id}-account`}
          value={accountId}
          onChange={(e) => setAccountId(e.target.value)}
          className="h-9 w-full rounded-md border border-input bg-background px-3 text-sm"
        >
          {accounts.map((a) => (
            <option key={a.id} value={a.id}>
              {a.aws_account_id} · {a.default_region} · verified
            </option>
          ))}
        </select>
      </div>

      <div className="space-y-1.5">
        <Label htmlFor={`${id}-image`}>Container image, pinned by digest</Label>
        <Input
          id={`${id}-image`}
          required
          placeholder="123456789012.dkr.ecr.us-east-1.amazonaws.com/app@sha256:…"
          value={image}
          onChange={(e) => setImage(e.target.value)}
          aria-describedby={`${id}-image-help`}
          className="font-mono text-xs"
        />
        <p
          id={`${id}-image-help`}
          className={`text-xs ${image && !imageOk ? 'text-destructive' : 'text-muted-foreground'}`}
        >
          Built by your own CI from the repository&apos;s Dockerfile. CloudPilot never builds images from analyzed code;
          a digest (not a tag) makes the deployment exactly reproducible.
        </p>
      </div>

      <div className="space-y-1.5">
        <Label htmlFor={`${id}-cidr`}>Who may reach the load balancer</Label>
        <div className="flex gap-2">
          <Input
            id={`${id}-cidr`}
            required
            placeholder="203.0.113.7/32"
            value={cidr}
            onChange={(e) => setCidr(e.target.value)}
            className="font-mono text-xs"
          />
          <Button type="button" variant="outline" onClick={detectIp} disabled={detecting}>
            <Crosshair className="size-4" aria-hidden />
            {detecting ? 'Detecting…' : 'Use my IP'}
          </Button>
        </div>
        <p className="text-xs text-muted-foreground">
          IPv4 CIDRs, comma-separated, no wider than /16. The whole internet (0.0.0.0/0) is refused here; use the public
          option below instead.
        </p>
        <label className="mt-2 flex items-start gap-2 rounded-lg border p-3 text-xs">
          <input
            type="checkbox"
            className="mt-0.5"
            checked={isPublic}
            onChange={(e) => setIsPublic(e.target.checked)}
          />
          <span>
            <strong>Public:</strong> anyone on the internet may open the app over HTTP (port 80 on the load balancer
            only). Use it to share the app with clients. The choice is recorded in the audit log; the CIDRs above still
            apply and the runner&apos;s health check uses them.
          </span>
        </label>
      </div>

      <div className="rounded-xl border bg-muted/30 p-3 text-xs text-muted-foreground">
        <p className="font-medium text-foreground">Plan summary</p>
        <p className="mt-1">
          Environment:{' '}
          <span className="font-mono font-semibold text-foreground">{environmentLabel(environment)}</span> · Account:{' '}
          <span className="font-mono">{selectedAccount?.aws_account_id ?? '—'}</span> (
          {selectedAccount?.default_region ?? '—'}) · Digest:{' '}
          <span className="font-mono">{imageOk ? shortDigest(image.trim()) : 'pending valid @sha256'}</span>
        </p>
      </div>

      {failure ? <ErrorState failure={failure} /> : null}

      <Button type="submit" size="lg" disabled={busy || !imageOk || !cidr || !accountId || !prodGateSatisfied}>
        {busy ? 'Queuing the plan…' : `Create ${environment} OpenTofu plan`}
      </Button>
    </form>
  )
}

'use client'

import { useCallback, useId, useState } from 'react'
import { Check, Copy, Loader2 } from 'lucide-react'
import { z } from 'zod'

import { ErrorState, Notice } from '@/components/app/states'
import { Panel } from '@/components/deployments/panel'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { apiFetch } from '@/lib/api/client'
import type { ApiFailure } from '@/lib/api/result'
import { DomainSchema, type Domain } from '@/lib/api/schemas'
import { usePoll } from '@/lib/use-poll'

const PURPOSE = {
  certificate: 'Proves the domain is yours (keep it: AWS renews the certificate with it)',
  traffic: 'Sends visitors to the application'
} as const

function CopyButton({ label, value }: { label: string; value: string }) {
  const [copied, setCopied] = useState(false)
  return (
    <Button
      type="button"
      variant="ghost"
      size="icon-xs"
      aria-label={copied ? 'Copied' : `Copy ${label}`}
      onClick={() => {
        void navigator.clipboard?.writeText(value)
        setCopied(true)
        setTimeout(() => setCopied(false), 1500)
      }}
    >
      {copied ? <Check aria-hidden /> : <Copy aria-hidden />}
    </Button>
  )
}

function Records({ domain }: { domain: Domain }) {
  return (
    <div className="overflow-x-auto rounded-xl border">
      <table className="w-full text-left text-sm">
        <caption className="sr-only">DNS records to add at your DNS provider</caption>
        <thead className="bg-muted/50 text-xs text-muted-foreground">
          <tr>
            {['Type', 'Name', 'Value', 'What it does'].map((heading) => (
              <th key={heading} scope="col" className="px-3 py-2 font-medium">
                {heading}
              </th>
            ))}
          </tr>
        </thead>
        <tbody className="divide-y">
          {domain.records.map((r) => (
            <tr key={r.purpose}>
              <td className="px-3 py-2 font-mono text-xs">{r.type}</td>
              {[r.name, r.value].map((value) => (
                <td key={value} className="px-3 py-2 font-mono text-xs">
                  <span className="flex items-center gap-1 break-all">
                    {value} <CopyButton label={value} value={value} />
                  </span>
                </td>
              ))}
              <td className="px-3 py-2 text-xs text-muted-foreground">{PURPOSE[r.purpose]}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

export function DomainPanel({
  environmentId,
  initial,
  onServer,
  canAdmin
}: {
  environmentId: string
  onServer: boolean
  initial: Domain | null
  canAdmin: boolean
}) {
  const id = useId()
  const path = `/environments/${environmentId}/domain`
  const [domain, setDomain] = useState(initial)
  const [name, setName] = useState('')
  const [busy, setBusy] = useState(false)
  const [failure, setFailure] = useState<ApiFailure | null>(null)
  const waiting = domain?.status === 'PENDING_VALIDATION'

  const check = useCallback(
    async (signal: AbortSignal) => {
      const result = await apiFetch(path, DomainSchema.nullable(), { signal })
      if (result.ok) setDomain(result.data)
      return { done: result.ok && result.data?.status !== 'PENDING_VALIDATION', changed: false }
    },
    [path]
  )
  usePoll(check, { enabled: waiting, intervalMs: 4000, maxMs: 30_000 })

  async function add(event: React.FormEvent) {
    event.preventDefault()
    setBusy(true)
    setFailure(null)
    const result = await apiFetch(path, DomainSchema, { method: 'POST', body: { name } })
    setBusy(false)
    if (result.ok) setDomain(result.data)
    else setFailure(result)
  }

  async function remove() {
    setBusy(true)
    setFailure(null)
    const result = await apiFetch(path, z.unknown(), { method: 'DELETE' })
    setBusy(false)
    if (result.ok) setDomain(null)
    else setFailure(result)
  }

  if (!domain) {
    return (
      <Panel
        title="Your own domain"
        description={
          onServer
            ? 'Without a domain, the environment answers on a port of your server without HTTPS. With one, the server gets a free certificate and renews it by itself.'
            : 'Every environment has HTTPS on an address of its own from the first deployment. Add your domain when you want visitors to see it; the certificate is free and renews by itself.'
        }
      >
        {canAdmin ? (
          <form onSubmit={(event) => void add(event)} className="flex flex-wrap items-end gap-2">
            <div className="min-w-64 flex-1 space-y-1.5">
              <Label htmlFor={id}>Domain</Label>
              <Input
                id={id}
                required
                placeholder="app.example.com"
                autoCapitalize="none"
                value={name}
                onChange={(event) => setName(event.target.value)}
              />
            </div>
            <Button type="submit" size="lg" disabled={busy}>
              {busy ? 'Adding…' : 'Add domain'}
            </Button>
          </form>
        ) : (
          <p className="text-sm text-muted-foreground">An admin or owner can add one.</p>
        )}
        {failure ? <ErrorState failure={failure} /> : null}
      </Panel>
    )
  }

  const live = domain.records.some((r) => r.purpose === 'traffic')
  return (
    <Panel
      title={domain.name}
      actions={
        canAdmin ? (
          <Button type="button" variant="outline" disabled={busy} onClick={() => void remove()}>
            Remove domain
          </Button>
        ) : null
      }
    >
      {waiting ? (
        <p role="status" className="flex items-center gap-2 text-sm">
          <Loader2 className="size-4 animate-spin text-info" aria-hidden />
          Add this record at your DNS provider. This page notices when it works.
        </p>
      ) : domain.status === 'ISSUED' ? (
        <Notice tone="success" title={onServer ? 'The domain leads to your server' : 'The certificate is ready'}>
          {onServer
            ? 'The next deployment puts it on the application; the certificate follows within a minute. Ports 80 and 443 have to be open.'
            : live
              ? 'Point your domain at the application with the second record.'
              : 'The next deployment puts the domain on the application and shows the record that sends visitors there.'}
        </Notice>
      ) : (
        <Notice tone="warning" title="AWS did not issue the certificate">
          Remove the domain and add it again. The DNS record has to be there within 72 hours.
        </Notice>
      )}
      {domain.records.length ? (
        <Records domain={domain} />
      ) : (
        <p className="text-sm text-muted-foreground">The record is on its way…</p>
      )}
      {failure ? <ErrorState failure={failure} /> : null}
    </Panel>
  )
}

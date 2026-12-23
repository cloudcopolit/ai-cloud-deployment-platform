'use client'

import { useCallback, useState } from 'react'
import { Loader2 } from 'lucide-react'
import { z } from 'zod'

import { ConfirmAction } from '@/components/app/confirm-action'
import { CopyButton } from '@/components/app/copy-button'
import { DataTable } from '@/components/app/data-table'
import { Field } from '@/components/app/field'
import { ErrorState, Notice } from '@/components/app/states'
import { Panel } from '@/components/deployments/panel'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { apiFetch } from '@/lib/api/client'
import type { ApiFailure } from '@/lib/api/result'
import { DomainSchema, type Domain } from '@/lib/api/schemas'
import { usePoll } from '@/lib/use-poll'

const PURPOSE = {
  certificate: 'Proves the domain is yours (keep it: AWS renews the certificate with it)',
  traffic: 'Sends visitors to the application'
} as const

function Records({ domain }: { domain: Domain }) {
  const text = (value: string, what: string) => (
    <span className="flex items-start gap-1">
      <code dir="ltr" className="font-mono text-xs break-all">
        {value}
      </code>
      <CopyButton text={value} what={what} />
    </span>
  )
  return (
    <DataTable
      caption="DNS records to add at your DNS provider"
      rows={domain.records}
      rowKey={(record) => record.purpose}
      empty={null}
      columns={[
        { id: 'type', header: 'Type', lead: true, cell: (record) => <span className="font-medium">{record.type}</span> },
        { id: 'name', header: 'Name', cell: (record) => text(record.name, 'the name') },
        { id: 'value', header: 'Value', cell: (record) => text(record.value, 'the value') },
        {
          id: 'what',
          header: 'What it does',
          cell: (record) => <span className="text-muted-foreground">{PURPOSE[record.purpose]}</span>
        }
      ]}
    />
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
    const result = await apiFetch(path, z.unknown(), { method: 'DELETE' })
    if (!result.ok) return result.message
    setDomain(null)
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
            <Field label="Domain" className="min-w-64 flex-1">
              {(control) => (
                <Input
                  {...control}
                  required
                  placeholder="app.example.com"
                  autoCapitalize="none"
                  value={name}
                  onChange={(event) => setName(event.target.value)}
                />
              )}
            </Field>
            <Button type="submit" disabled={busy}>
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
          <ConfirmAction
            strength="ask"
            title={`Remove ${domain.name}?`}
            consequences={
              <p>
                Visitors who use this name see an error after the next deployment. The environment keeps its own address, and you
                can add the domain again.
              </p>
            }
            confirm="Remove domain"
            working="Removing…"
            onConfirm={remove}
          >
            <Button variant="outline">Remove domain…</Button>
          </ConfirmAction>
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

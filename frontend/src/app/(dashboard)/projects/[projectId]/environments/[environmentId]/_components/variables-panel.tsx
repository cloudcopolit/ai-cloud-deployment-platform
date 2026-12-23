'use client'

import { useState } from 'react'
import { ClipboardPaste, KeyRound, Plus, Trash2 } from 'lucide-react'

import { ConfirmAction } from '@/components/app/confirm-action'
import { DataTable, type Column } from '@/components/app/data-table'
import { CheckboxField, Field, Option } from '@/components/app/field'
import { ErrorState, Notice } from '@/components/app/states'
import { Time } from '@/components/app/time'
import { Panel } from '@/components/deployments/panel'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Textarea } from '@/components/ui/textarea'
import { apiFetch } from '@/lib/api/client'
import type { ApiFailure } from '@/lib/api/result'
import { VariablesSchema, type Variable, type Variables } from '@/lib/api/schemas'
import { looksSecret, parseDotEnv, type ParsedVariable } from '@/lib/deployments/helpers'

type Change = { set?: { name: string; kind: 'plain' | 'secret'; value: string }[]; remove?: string[] }

function useVariables(environmentId: string, initial: Variables) {
  const [data, setData] = useState(initial)
  const [failure, setFailure] = useState<ApiFailure | null>(null)
  const [busy, setBusy] = useState(false)

  /** The message when it did not work. */
  async function save(change: Change): Promise<string | void> {
    setBusy(true)
    setFailure(null)
    const result = await apiFetch(`/environments/${environmentId}/variables`, VariablesSchema, {
      method: 'PUT',
      body: change
    })
    setBusy(false)
    if (result.ok) setData(result.data)
    else {
      setFailure(result)
      return result.message
    }
  }
  return { data, failure, busy, save }
}

function VariableForm({
  name: fixedName,
  secret: startSecret,
  busy,
  save,
  close
}: {
  name?: string
  secret: boolean
  busy: boolean
  save: (change: Change) => Promise<string | void>
  close: () => void
}) {
  const [name, setName] = useState(fixedName ?? '')
  const [value, setValue] = useState('')
  const [secret, setSecret] = useState(startSecret)
  const [touched, setTouched] = useState(false)

  async function submit(event: React.FormEvent) {
    event.preventDefault()
    if (!(await save({ set: [{ name, kind: secret ? 'secret' : 'plain', value }] }))) close()
  }

  return (
    <form onSubmit={(event) => void submit(event)} className="space-y-3 rounded-xl border border-border-strong p-4">
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Name">
          {(control) => (
            <Input
              {...control}
              required
              readOnly={Boolean(fixedName)}
              pattern="[A-Za-z_][A-Za-z0-9_]*"
              title="Letters, numbers and underscores"
              autoComplete="off"
              className="font-mono"
              value={name}
              onChange={(event) => {
                setName(event.target.value)
                if (!touched) setSecret(looksSecret(event.target.value))
              }}
            />
          )}
        </Field>
        <Field label="Value">
          {(control) => (
            <Input
              {...control}
              required
              type={secret ? 'password' : 'text'}
              autoComplete="off"
              className="font-mono"
              value={value}
              onChange={(event) => setValue(event.target.value)}
            />
          )}
        </Field>
      </div>
      <Option
        title="Secret"
        text="Goes straight to AWS Secrets Manager in your account, or is sealed so that only your server can read it. CloudPilot can never show it again."
        checked={secret}
        onChange={(on) => {
          setTouched(true)
          setSecret(on)
        }}
      />
      <div className="flex gap-2">
        <Button type="submit" disabled={busy}>
          {busy ? 'Saving…' : 'Save'}
        </Button>
        <Button type="button" variant="ghost" onClick={close}>
          Cancel
        </Button>
      </div>
    </form>
  )
}

function DotEnvImport({ busy, save, close }: { busy: boolean; save: (c: Change) => Promise<string | void>; close: () => void }) {
  const [text, setText] = useState('')
  const [items, setItems] = useState<ParsedVariable[] | null>(null)

  async function submit() {
    const set = (items ?? []).map((v) => ({
      name: v.name,
      kind: v.secret ? ('secret' as const) : ('plain' as const),
      value: v.value
    }))
    if (!(await save({ set }))) close()
  }

  return (
    <div className="space-y-3 rounded-xl border border-border-strong p-4">
      {items === null ? (
        <>
          <Field label="Contents of a .env file" hint="It is read in your browser. Nothing is sent before you save.">
            {(control) => (
              <Textarea
                {...control}
                rows={6}
                spellCheck={false}
                autoComplete="off"
                placeholder={'LOG_LEVEL=info\nJWT_SECRET=…'}
                className="font-mono text-xs"
                value={text}
                onChange={(event) => setText(event.target.value)}
              />
            )}
          </Field>
          <div className="flex gap-2">
            <Button
              type="button"
              disabled={!parseDotEnv(text).length}
              onClick={() => {
                setItems(parseDotEnv(text))
                setText('')
              }}
            >
              Check {parseDotEnv(text).length} {parseDotEnv(text).length === 1 ? 'variable' : 'variables'}
            </Button>
            <Button type="button" variant="ghost" onClick={close}>
              Cancel
            </Button>
          </div>
        </>
      ) : (
        <>
          <p className="text-sm">Which of these are secrets?</p>
          <ul className="divide-y rounded-lg border bg-background">
            {items.map((item, index) => (
              <li key={item.name} className="px-3 py-2">
                <CheckboxField
                  checked={item.secret}
                  onChange={(event) => setItems(items.map((v, i) => (i === index ? { ...v, secret: event.target.checked } : v)))}
                >
                  <code className="font-mono text-xs break-all">{item.name}</code> is a secret
                </CheckboxField>
              </li>
            ))}
          </ul>
          <div className="flex gap-2">
            <Button type="button" disabled={busy} onClick={() => void submit()}>
              {busy ? 'Saving…' : `Save ${items.length} ${items.length === 1 ? 'variable' : 'variables'}`}
            </Button>
            <Button type="button" variant="ghost" onClick={close}>
              Cancel
            </Button>
          </div>
        </>
      )}
    </div>
  )
}

type Open = { kind: 'form'; name?: string; secret: boolean } | { kind: 'import' } | null

const COLUMNS: Column<Variable>[] = [
  {
    id: 'name',
    header: 'Name',
    lead: true,
    by: (v) => v.name,
    cell: (v) => <code className="font-mono text-[0.8125rem] font-medium break-all">{v.name}</code>
  },
  {
    id: 'value',
    header: 'Value',
    cell: (v) =>
      v.kind === 'secret' ? (
        <span className="inline-flex items-center gap-1.5 text-muted-foreground">
          <KeyRound className="size-3.5" aria-hidden /> secret, only you have it
        </span>
      ) : (
        <code className="font-mono text-[0.8125rem] break-all">{v.plain_value}</code>
      )
  },
  { id: 'changed', header: 'Changed', by: (v) => v.updated_at, cell: (v) => <Time at={v.updated_at} /> }
]

export function VariablesPanel({
  environmentId,
  initial,
  canAdmin
}: {
  environmentId: string
  initial: Variables
  canAdmin: boolean
}) {
  const { data, failure, busy, save } = useVariables(environmentId, initial)
  const [open, setOpen] = useState<Open>(null)
  const close = () => setOpen(null)
  const actions: Column<Variable> = {
    id: 'actions',
    header: 'Change it',
    align: 'end',
    cell: (v) => (
      <span className="inline-flex gap-1">
        <Button
          variant="outline"
          size="sm"
          disabled={busy}
          onClick={() => setOpen({ kind: 'form', name: v.name, secret: v.kind === 'secret' })}
        >
          {v.kind === 'secret' ? 'Replace' : 'Change'}
          <span className="sr-only"> {v.name}</span>
        </Button>
        <ConfirmAction
          strength="ask"
          title={`Remove ${v.name}?`}
          consequences={
            <p>
              The next release starts without it.
              {v.kind === 'secret' ? ' Its value is deleted, and nobody here can show it to you again.' : ''}
            </p>
          }
          confirm="Remove"
          working="Removing…"
          onConfirm={() => save({ remove: [v.name] })}
        >
          <Button variant="ghost" size="icon-sm" disabled={busy} aria-label={`Remove ${v.name}`}>
            <Trash2 aria-hidden />
          </Button>
        </ConfirmAction>
      </span>
    )
  }

  return (
    <div className="space-y-6">
      {data.pending ? (
        <Notice tone="warning" title="Changes wait for a release">
          The running release was started with older values. The next one uses these.
        </Notice>
      ) : null}
      {data.missing.length ? (
        <Notice tone="warning" title="The code reads variables that have no value here">
          <ul className="mt-1 flex flex-wrap gap-2">
            {data.missing.map((name) => (
              <li key={name}>
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  className="font-mono"
                  disabled={!canAdmin}
                  onClick={() => setOpen({ kind: 'form', name, secret: looksSecret(name) })}
                >
                  <Plus aria-hidden /> {name}
                </Button>
              </li>
            ))}
          </ul>
        </Notice>
      ) : null}
      <Panel
        title="Variables"
        description="What the application finds in its environment. The database's address and password are added by themselves."
        actions={
          canAdmin && open === null ? (
            <div className="flex flex-wrap gap-2">
              <Button type="button" variant="outline" onClick={() => setOpen({ kind: 'import' })}>
                <ClipboardPaste aria-hidden /> Paste a .env file
              </Button>
              <Button type="button" onClick={() => setOpen({ kind: 'form', secret: false })}>
                <Plus aria-hidden /> Add variable
              </Button>
            </div>
          ) : null
        }
      >
        {open?.kind === 'form' ? (
          <VariableForm key={open.name ?? 'new'} name={open.name} secret={open.secret} busy={busy} save={save} close={close} />
        ) : open?.kind === 'import' ? (
          <DotEnvImport busy={busy} save={save} close={close} />
        ) : null}
        {failure ? <ErrorState failure={failure} /> : null}
        <DataTable
          caption="Variables of this environment"
          rows={data.variables}
          rowKey={(v) => v.name}
          columns={canAdmin ? [...COLUMNS, actions] : COLUMNS}
          empty={<p className="text-sm text-muted-foreground">No variables yet.</p>}
        />
      </Panel>
    </div>
  )
}

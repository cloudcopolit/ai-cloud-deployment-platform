'use client'

import { useState } from 'react'
import { ClipboardPaste, Dices, KeyRound, Plus, Sparkles, Trash2 } from 'lucide-react'

import { ConfirmAction } from '@/components/app/confirm-action'
import { DataTable, type Column } from '@/components/app/data-table'
import { Disclosure } from '@/components/app/disclosure'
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
import { useLive } from '@/lib/query/use-live'
import { knownValues, looksSecret, parseDotEnv, type NewValue, type ParsedVariable } from '@/lib/deployments/helpers'

type Change = { set?: NewValue[]; remove?: string[] }

function useVariables(environmentId: string, initial: Variables) {
  const path = `/environments/${environmentId}/variables`
  // a release takes the values that wait, and somebody else may set the ones that are missing
  const { data = initial, set } = useLive({
    path,
    schema: VariablesSchema,
    initial,
    live: (now) => now !== undefined && (now.pending || now.missing.length > 0),
    pace: { every: 10_000, slowest: 60_000 }
  })
  const [failure, setFailure] = useState<ApiFailure | null>(null)
  const [busy, setBusy] = useState(false)

  /** The message when it did not work. */
  async function save(change: Change): Promise<string | void> {
    setBusy(true)
    setFailure(null)
    const result = await apiFetch(path, VariablesSchema, {
      method: 'PUT',
      body: change
    })
    setBusy(false)
    if (result.ok) set(result.data)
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

  async function makeUp() {
    if (!(await save({ set: [{ name, kind: 'secret', generate: true }] }))) close()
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
        <Field
          label="Value"
          hint={secret ? undefined : 'It may name what CloudPilot knows: {{APP_URL}}, {{DB_HOST}}, {{REDIS_URL}}.'}
        >
          {(control) => (
            <Input
              {...control}
              required={secret}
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
        {secret && !value && name ? (
          <Button type="button" variant="outline" disabled={busy} onClick={() => void makeUp()}>
            <Dices aria-hidden /> Make one up
          </Button>
        ) : null}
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

/** Names without a value here, and what CloudPilot would put there. */
function Wanted({
  names,
  suggested,
  disabled,
  choose
}: {
  names: string[]
  suggested: Variables['suggested']
  disabled: boolean
  choose: (name: string) => void
}) {
  return (
    <ul className="mt-2 divide-y rounded-lg border bg-background">
      {names.map((name) => {
        const suggestion = suggested[name]
        return (
          <li key={name} className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1 px-3 py-1.5 text-sm">
            <code className="font-mono text-[0.8125rem] break-all">{name}</code>
            <span className="flex items-center gap-3 text-xs text-muted-foreground">
              {suggestion ? (
                suggestion.value === null ? (
                  'a random secret'
                ) : (
                  <code className="font-mono break-all">{suggestion.value || 'empty: the same address'}</code>
                )
              ) : null}
              <Button type="button" variant="ghost" size="sm" disabled={disabled} onClick={() => choose(name)}>
                Set
                <span className="sr-only"> {name}</span>
              </Button>
            </span>
          </li>
        )
      })}
    </ul>
  )
}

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
  const ask = (name: string) => setOpen({ kind: 'form', name, secret: looksSecret(name) })
  const known = knownValues(data)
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
          <Wanted names={data.missing} suggested={data.suggested} disabled={!canAdmin || busy} choose={ask} />
          {canAdmin && known.length ? (
            <div className="mt-3 flex flex-wrap items-center gap-3">
              <Button type="button" size="sm" disabled={busy} onClick={() => void save({ set: known })}>
                <Sparkles className="text-current!" aria-hidden />{' '}
                {known.length === 1 ? 'Fill in the one we know' : `Fill in the ${known.length} we know`}
              </Button>
              <span className="text-xs text-muted-foreground">You can change them afterwards.</span>
            </div>
          ) : null}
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
      {data.optional.length ? (
        <Disclosure title={`${data.optional.length} more that have a value of their own in the code`}>
          <Wanted names={data.optional} suggested={data.suggested} disabled={!canAdmin || busy} choose={ask} />
        </Disclosure>
      ) : null}
    </div>
  )
}

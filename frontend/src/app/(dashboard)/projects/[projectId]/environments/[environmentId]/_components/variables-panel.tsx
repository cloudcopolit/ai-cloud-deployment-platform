'use client'

import { useId, useState } from 'react'
import { ClipboardPaste, KeyRound, Plus, Trash2 } from 'lucide-react'

import { ErrorState, Notice } from '@/components/app/states'
import { Panel } from '@/components/deployments/panel'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { apiFetch } from '@/lib/api/client'
import type { ApiFailure } from '@/lib/api/result'
import { VariablesSchema, type Variable, type Variables } from '@/lib/api/schemas'
import { looksSecret, parseDotEnv, type ParsedVariable } from '@/lib/deployments/helpers'
import { formatRelative } from '@/lib/format'

type Change = { set?: { name: string; kind: 'plain' | 'secret'; value: string }[]; remove?: string[] }

function useVariables(environmentId: string, initial: Variables) {
  const [data, setData] = useState(initial)
  const [failure, setFailure] = useState<ApiFailure | null>(null)
  const [busy, setBusy] = useState(false)

  async function save(change: Change): Promise<boolean> {
    setBusy(true)
    setFailure(null)
    const result = await apiFetch(`/environments/${environmentId}/variables`, VariablesSchema, {
      method: 'PUT',
      body: change
    })
    setBusy(false)
    if (result.ok) setData(result.data)
    else setFailure(result)
    return result.ok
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
  save: (change: Change) => Promise<boolean>
  close: () => void
}) {
  const id = useId()
  const [name, setName] = useState(fixedName ?? '')
  const [value, setValue] = useState('')
  const [secret, setSecret] = useState(startSecret)
  const [touched, setTouched] = useState(false)

  async function submit(event: React.FormEvent) {
    event.preventDefault()
    if (await save({ set: [{ name, kind: secret ? 'secret' : 'plain', value }] })) close()
  }

  return (
    <form onSubmit={(event) => void submit(event)} className="space-y-3 rounded-xl border bg-muted/30 p-3">
      <div className="grid gap-3 sm:grid-cols-2">
        <div className="space-y-1.5">
          <Label htmlFor={`${id}-name`}>Name</Label>
          <Input
            id={`${id}-name`}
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
        </div>
        <div className="space-y-1.5">
          <Label htmlFor={`${id}-value`}>Value</Label>
          <Input
            id={`${id}-value`}
            required
            type={secret ? 'password' : 'text'}
            autoComplete="off"
            className="font-mono"
            value={value}
            onChange={(event) => setValue(event.target.value)}
          />
        </div>
      </div>
      <label className="flex items-start gap-2 text-sm">
        <input
          type="checkbox"
          className="mt-1"
          checked={secret}
          onChange={(event) => {
            setTouched(true)
            setSecret(event.target.checked)
          }}
        />
        <span>
          Secret
          <span className="block text-xs text-muted-foreground">
            Goes straight to AWS Secrets Manager in your account, or is sealed so that only your server can read it.
            CloudPilot can never show it again.
          </span>
        </span>
      </label>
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

function DotEnvImport({ busy, save, close }: { busy: boolean; save: (c: Change) => Promise<boolean>; close: () => void }) {
  const id = useId()
  const [text, setText] = useState('')
  const [items, setItems] = useState<ParsedVariable[] | null>(null)

  async function submit() {
    const set = (items ?? []).map((v) => ({
      name: v.name,
      kind: v.secret ? ('secret' as const) : ('plain' as const),
      value: v.value
    }))
    if (await save({ set })) close()
  }

  return (
    <div className="space-y-3 rounded-xl border bg-muted/30 p-3">
      {items === null ? (
        <>
          <Label htmlFor={id}>Paste the contents of a .env file</Label>
          <textarea
            id={id}
            rows={6}
            spellCheck={false}
            autoComplete="off"
            placeholder={'LOG_LEVEL=info\nJWT_SECRET=…'}
            className="w-full rounded-lg border border-input bg-background p-2.5 font-mono text-xs outline-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50"
            value={text}
            onChange={(event) => setText(event.target.value)}
          />
          <div className="flex gap-2">
            <Button
              type="button"
              disabled={!parseDotEnv(text).length}
              onClick={() => {
                setItems(parseDotEnv(text))
                setText('')
              }}
            >
              Check {parseDotEnv(text).length} variable(s)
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
                <label className="flex items-center justify-between gap-3 text-sm">
                  <span className="min-w-0 truncate font-mono text-xs">{item.name}</span>
                  <span className="flex shrink-0 items-center gap-2 text-xs">
                    <input
                      type="checkbox"
                      checked={item.secret}
                      onChange={(event) =>
                        setItems(items.map((v, i) => (i === index ? { ...v, secret: event.target.checked } : v)))
                      }
                    />
                    secret
                  </span>
                </label>
              </li>
            ))}
          </ul>
          <div className="flex gap-2">
            <Button type="button" disabled={busy} onClick={() => void submit()}>
              {busy ? 'Saving…' : `Save ${items.length} variable(s)`}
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

function VariableRow({
  variable: v,
  canAdmin,
  busy,
  edit,
  remove
}: {
  variable: Variable
  canAdmin: boolean
  busy: boolean
  edit: () => void
  remove: () => void
}) {
  return (
    <tr>
      <th scope="row" className="px-3 py-2 font-mono text-xs font-medium break-all">
        {v.name}
      </th>
      <td className="px-3 py-2 font-mono text-xs break-all">
        {v.kind === 'secret' ? (
          <span className="inline-flex items-center gap-1.5 font-sans text-muted-foreground">
            <KeyRound className="size-3.5" aria-hidden /> secret, only you have it
          </span>
        ) : (
          v.plain_value
        )}
      </td>
      <td className="px-3 py-2 text-xs whitespace-nowrap text-muted-foreground">{formatRelative(v.updated_at)}</td>
      {canAdmin ? (
        <td className="px-3 py-2 text-right whitespace-nowrap">
          <Button type="button" variant="ghost" size="sm" disabled={busy} onClick={edit}>
            {v.kind === 'secret' ? 'Replace' : 'Change'}
            <span className="sr-only"> {v.name}</span>
          </Button>
          <Button type="button" variant="ghost" size="icon-sm" disabled={busy} onClick={remove} aria-label={`Remove ${v.name}`}>
            <Trash2 aria-hidden />
          </Button>
        </td>
      ) : null}
    </tr>
  )
}

type Open = { kind: 'form'; name?: string; secret: boolean } | { kind: 'import' } | null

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

  return (
    <div className="space-y-6">
      {data.pending ? (
        <Notice tone="warning" title="Changes are waiting for a deployment">
          The running release was started with older values. Deploy again to use these.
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
          <VariableForm
            key={open.name ?? 'new'}
            name={open.name}
            secret={open.secret}
            busy={busy}
            save={save}
            close={close}
          />
        ) : open?.kind === 'import' ? (
          <DotEnvImport busy={busy} save={save} close={close} />
        ) : null}
        {failure ? <ErrorState failure={failure} /> : null}
        {data.variables.length ? (
          <div className="overflow-x-auto rounded-xl border">
            <table className="w-full text-left text-sm">
              <caption className="sr-only">Variables of this environment</caption>
              <thead className="bg-muted/50 text-xs text-muted-foreground">
                <tr>
                  <th scope="col" className="px-3 py-2 font-medium">
                    Name
                  </th>
                  <th scope="col" className="px-3 py-2 font-medium">
                    Value
                  </th>
                  <th scope="col" className="px-3 py-2 font-medium">
                    Changed
                  </th>
                  {canAdmin ? (
                    <th scope="col" className="px-3 py-2">
                      <span className="sr-only">Actions</span>
                    </th>
                  ) : null}
                </tr>
              </thead>
              <tbody className="divide-y">
                {data.variables.map((v) => (
                  <VariableRow
                    key={v.name}
                    variable={v}
                    canAdmin={canAdmin}
                    busy={busy}
                    edit={() => setOpen({ kind: 'form', name: v.name, secret: v.kind === 'secret' })}
                    remove={() => void save({ remove: [v.name] })}
                  />
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <p className="text-sm text-muted-foreground">No variables yet.</p>
        )}
      </Panel>
    </div>
  )
}

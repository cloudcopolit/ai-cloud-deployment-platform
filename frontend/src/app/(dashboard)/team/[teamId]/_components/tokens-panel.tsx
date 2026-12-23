import { useState } from 'react'
import { z } from 'zod'

import { CopyOnce } from '@/components/app/copy-once'
import { ConfirmAction } from '@/components/app/confirm-action'
import { DataTable } from '@/components/app/data-table'
import { CheckboxField, Field } from '@/components/app/field'
import { Section } from '@/components/app/section'
import { ErrorState } from '@/components/app/states'
import { Time } from '@/components/app/time'
import { Panel } from '@/components/deployments/panel'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Select } from '@/components/ui/select'
import { ApiTokenCreatedSchema, type ApiToken } from '@/lib/api/schemas'
import { useChange } from './use-change'

const SCOPES = [
  { id: 'deploy', title: 'Plan deployments', text: 'Analyze, deploy, promote, go back, cancel. A person still approves.' },
  { id: 'variables', title: 'Set variables', text: 'Plain values and secrets of environments.' },
  {
    id: 'approve',
    title: 'Approve plans',
    text: 'Lets a machine change your AWS account without a person. Only for a pipeline you trust that much.'
  }
]
const MAY: Record<string, string> = {
  read: 'read',
  deploy: 'plan deployments',
  variables: 'set variables',
  approve: 'approve plans'
}
const DAYS = [7, 30, 90, 180, 365]

export function TokensPanel({ teamId, myId, tokens }: { teamId: string; myId: string; tokens: ApiToken[] }) {
  const [name, setName] = useState('')
  const [scopes, setScopes] = useState<string[]>([])
  const [days, setDays] = useState(90)
  const [token, setToken] = useState<string | null>(null)
  const { busy, failure, change } = useChange()
  const path = `/teams/${teamId}/tokens`

  async function create() {
    const made = await change('POST', path, ApiTokenCreatedSchema, { name, scopes: ['read', ...scopes], expires_in_days: days })
    if (!made) return
    setToken(made.token)
    setName('')
    setScopes([])
  }

  return (
    <div className="grid gap-x-10 gap-y-8 wide:grid-cols-[minmax(0,1fr)_24rem]">
      <Section id="tokens" title="Tokens">
        <p className="max-w-prose text-sm text-muted-foreground">
          For the cloudpilot command and for pipelines. A token acts in your name, in this team only.
        </p>
        <DataTable
          caption="API tokens"
          rows={tokens}
          rowKey={(t) => t.id}
          wide
          empty={<p className="text-sm text-muted-foreground">No tokens yet.</p>}
          columns={[
            {
              id: 'name',
              header: 'Name',
              lead: true,
              cell: (t) => (
                <>
                  <span className="block font-medium break-words">{t.name}</span>
                  <code className="font-mono text-xs text-muted-foreground">{t.prefix}…</code>
                </>
              )
            },
            { id: 'may', header: 'May', cell: (t) => t.scopes.map((scope) => MAY[scope] ?? scope).join(', ') },
            { id: 'of', header: 'Of', cell: (t) => (t.user_id === myId ? 'you' : (t.user_name ?? 'somebody')) },
            {
              id: 'used',
              header: 'Last used',
              by: (t) => t.last_used_at ?? '',
              cell: (t) => (t.last_used_at ? <Time at={t.last_used_at} /> : 'never')
            },
            { id: 'ends', header: 'Ends', by: (t) => t.expires_at, cell: (t) => <Time at={t.expires_at} /> },
            {
              id: 'revoke',
              header: 'Access',
              align: 'end',
              cell: (t) => (
                <ConfirmAction
                  strength="ask"
                  title={`Revoke ${t.name}?`}
                  consequences={<p>Whatever uses it stops working at once. This cannot be undone; you can make a new one.</p>}
                  confirm="Revoke"
                  working="Revoking…"
                  onConfirm={async () => {
                    const gone = await change('DELETE', `${path}/${t.id}`, z.unknown())
                    if (gone === null) return 'It did not work. The page says why.'
                  }}
                >
                  <Button variant="outline" size="sm" disabled={busy}>
                    Revoke…<span className="sr-only"> {t.name}</span>
                  </Button>
                </ConfirmAction>
              )
            }
          ]}
        />
      </Section>
      <Panel title="New token">
        <form
          className="space-y-4"
          onSubmit={(event) => {
            event.preventDefault()
            void create()
          }}
        >
          <Field label="What is it for?">
            {(control) => (
              <Input
                {...control}
                required
                maxLength={60}
                autoComplete="off"
                placeholder="My laptop"
                value={name}
                onChange={(event) => setName(event.target.value)}
              />
            )}
          </Field>
          <fieldset className="space-y-2">
            <legend className="text-sm font-medium">It can read everything you can read. What else?</legend>
            {SCOPES.map((scope) => (
              <CheckboxField
                key={scope.id}
                checked={scopes.includes(scope.id)}
                onChange={(event) =>
                  setScopes((old) => (event.target.checked ? [...old, scope.id] : old.filter((one) => one !== scope.id)))
                }
              >
                {scope.title}
                <span className="block text-xs text-muted-foreground">{scope.text}</span>
              </CheckboxField>
            ))}
          </fieldset>
          <Field label="It ends after">
            {(control) => (
              <Select {...control} value={days} onChange={(event) => setDays(Number(event.target.value))}>
                {DAYS.map((d) => (
                  <option key={d} value={d}>
                    {d} days
                  </option>
                ))}
              </Select>
            )}
          </Field>
          <Button type="submit" disabled={busy}>
            Create the token
          </Button>
        </form>
        {failure ? <ErrorState failure={failure} /> : null}
        {token ? (
          <CopyOnce label="Token" value={token}>
            Copy it now. We keep only its fingerprint and cannot show it again.
          </CopyOnce>
        ) : null}
      </Panel>
    </div>
  )
}

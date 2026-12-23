import { useId, useState } from 'react'
import { z } from 'zod'

import { CopyOnce } from '@/components/app/copy-once'
import { ErrorState } from '@/components/app/states'
import { Panel } from '@/components/deployments/panel'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Select } from '@/components/ui/select'
import { ApiTokenCreatedSchema, type ApiToken } from '@/lib/api/schemas'
import { formatRelative } from '@/lib/format'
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
const DAYS = [7, 30, 90, 180, 365]

export function TokensPanel({ teamId, myId, tokens }: { teamId: string; myId: string; tokens: ApiToken[] }) {
  const id = useId()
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
    <div className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_26rem]">
      <Panel
        title="Tokens"
        description="For the cloudpilot command and for pipelines. A token acts in your name, in this team only."
      >
        {tokens.length ? (
          <ul className="divide-y">
            {tokens.map((t) => (
              <li key={t.id} className="flex flex-wrap items-center gap-3 py-3 first:pt-0 last:pb-0">
                <div className="min-w-0 flex-1 text-sm">
                  <p className="truncate font-medium">
                    {t.name} <span className="font-mono text-xs font-normal text-muted-foreground">{t.prefix}…</span>
                  </p>
                  <p className="text-xs text-muted-foreground">
                    {t.scopes.join(', ')} · {t.user_id === myId ? 'yours' : `of ${t.user_name ?? 'somebody'}`} ·{' '}
                    {t.last_used_at ? `used ${formatRelative(t.last_used_at)}` : 'never used'} · ends{' '}
                    {new Date(t.expires_at).toLocaleDateString()}
                  </p>
                </div>
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  disabled={busy}
                  aria-label={`Revoke ${t.name}`}
                  onClick={() => void change('DELETE', `${path}/${t.id}`, z.unknown())}
                >
                  Revoke
                </Button>
              </li>
            ))}
          </ul>
        ) : (
          <p className="text-sm text-muted-foreground">No tokens yet.</p>
        )}
      </Panel>
      <Panel title="New token">
        <form
          className="space-y-4"
          onSubmit={(event) => {
            event.preventDefault()
            void create()
          }}
        >
          <div className="space-y-1.5">
            <Label htmlFor={`${id}-name`}>What is it for?</Label>
            <Input
              id={`${id}-name`}
              required
              maxLength={60}
              autoComplete="off"
              placeholder="My laptop"
              value={name}
              onChange={(event) => setName(event.target.value)}
            />
          </div>
          <fieldset className="space-y-2">
            <legend className="text-sm font-medium">It can read everything you can read. What else?</legend>
            {SCOPES.map((scope) => (
              <label key={scope.id} className="flex items-start gap-2 text-sm">
                <input
                  type="checkbox"
                  className="mt-1"
                  checked={scopes.includes(scope.id)}
                  onChange={(event) =>
                    setScopes((old) => (event.target.checked ? [...old, scope.id] : old.filter((s) => s !== scope.id)))
                  }
                />
                <span>
                  {scope.title}
                  <span className="block text-xs text-muted-foreground">{scope.text}</span>
                </span>
              </label>
            ))}
          </fieldset>
          <div className="space-y-1.5">
            <Label htmlFor={`${id}-days`}>It ends after</Label>
            <Select id={`${id}-days`} value={days} onChange={(event) => setDays(Number(event.target.value))}>
              {DAYS.map((d) => (
                <option key={d} value={d}>
                  {d} days
                </option>
              ))}
            </Select>
          </div>
          <Button type="submit" size="lg" disabled={busy}>
            Create the token
          </Button>
        </form>
        {failure ? <ErrorState failure={failure} /> : null}
        {token ? (
          <CopyOnce label="Token" value={token}>
            Copy it now. CloudPilot keeps only its fingerprint and cannot show it again.
          </CopyOnce>
        ) : null}
      </Panel>
    </div>
  )
}

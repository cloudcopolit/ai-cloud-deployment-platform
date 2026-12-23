import { useState } from 'react'

import { Field, NumberField, Option } from '@/components/app/field'
import { Money } from '@/components/app/money'
import { SaveBar } from '@/components/app/save-bar'
import { ErrorState } from '@/components/app/states'
import { Panel } from '@/components/deployments/panel'
import { PreviewList } from '@/components/deployments/preview-list'
import { Input } from '@/components/ui/input'
import { Skeleton } from '@/components/ui/skeleton'
import { apiFetch } from '@/lib/api/client'
import type { ApiFailure } from '@/lib/api/result'
import { PreviewsSchema, type Environment, type PreviewRule, type Previews } from '@/lib/api/schemas'
import { changedParts, PREVIEW_NAMES } from '@/lib/deployments/previews'
import { may } from '@/lib/permissions'
import { useLoaded } from '@/lib/use-loaded'
import { usePoll } from '@/lib/use-poll'

function RuleForm({
  environment,
  data,
  onSaved
}: {
  environment: Environment
  data: Previews
  onSaved: (data: Previews) => void
}) {
  const [rule, setRule] = useState(data.rule)
  const [state, setState] = useState<'editing' | 'saving' | 'saved' | 'failed'>('editing')
  const [failure, setFailure] = useState<ApiFailure | null>(null)
  const disabled = !may(environment, 'environments') || state === 'saving'
  const set = (change: Partial<PreviewRule>) => setRule((old) => ({ ...old, ...change }))
  const wanted = { ...rule, branch: rule.branch?.trim() || null, label: rule.label?.trim() || null }

  async function save() {
    setState('saving')
    const answer = await apiFetch(`/environments/${environment.id}/previews`, PreviewsSchema, { method: 'PUT', body: wanted })
    setState(answer.ok ? 'saved' : 'failed')
    setFailure(answer.ok ? null : answer)
    if (answer.ok) onSaved(answer.data)
  }

  return (
    <form
      className="space-y-4"
      onSubmit={(event) => {
        event.preventDefault()
        void save()
      }}
    >
      <Option
        title="Make a copy for each open pull request"
        text={
          <>
            Turning this on approves their plans in advance: whatever keeps the rules and the budget below. It ends when you are
            no longer an admin. Pull requests from forks never get one.
          </>
        }
        checked={rule.on}
        disabled={disabled}
        onChange={(on) => set({ on })}
      />
      {rule.on ? (
        <>
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Only with this label" optional hint="Somebody sets it there to ask for a copy.">
              {(control) => (
                <Input
                  {...control}
                  value={rule.label ?? ''}
                  placeholder="preview"
                  maxLength={50}
                  disabled={disabled}
                  onChange={(event) => set({ label: event.target.value })}
                />
              )}
            </Field>
            <Field label="Only into this branch" optional>
              {(control) => (
                <Input
                  {...control}
                  value={rule.branch ?? ''}
                  placeholder="main"
                  maxLength={255}
                  disabled={disabled}
                  onChange={(event) => set({ branch: event.target.value })}
                />
              )}
            </Field>
            <NumberField
              label="At most at the same time"
              value={rule.most}
              min={1}
              max={10}
              disabled={disabled}
              onChange={(most) => set({ most })}
            />
            <NumberField
              label="Days after the last push"
              value={rule.days}
              min={1}
              max={14}
              disabled={disabled}
              onChange={(days) => set({ days })}
            />
          </div>
          {environment.server_id ? null : (
            <>
              <NumberField
                label="Budget of each copy (USD a month)"
                hint="A plan that costs more is blocked."
                value={rule.monthly_budget_usd}
                min={1}
                max={1000}
                disabled={disabled}
                onChange={(monthly_budget_usd) => set({ monthly_budget_usd })}
              />
              {typeof data.monthly_usd === 'number' ? (
                <p className="text-sm">
                  A copy costs about <Money usd={data.monthly_usd / 30} className="font-medium" /> a day, paid to AWS. Its first
                  release takes a while, because AWS makes a new database and network for it.
                </p>
              ) : null}
            </>
          )}
          <Option
            title={`Give them the secrets of ${environment.name}`}
            text="Whoever can push to a branch can then read them with code. Without this, a copy gets the plain variables only."
            checked={rule.with_secrets}
            disabled={disabled}
            onChange={(with_secrets) => set({ with_secrets })}
          />
        </>
      ) : null}
      {data.approved_by ? <p className="text-xs text-muted-foreground">Allowed in advance by {data.approved_by}.</p> : null}
      {failure ? <ErrorState failure={failure} /> : null}
      <SaveBar
        changed={changedParts(PREVIEW_NAMES, data.rule, wanted)}
        state={state}
        said={wanted.on ? 'Saved. CloudPilot looks at the pull requests now.' : 'Saved. Copies that exist are removed now.'}
        onDiscard={() => setRule(data.rule)}
      />
    </form>
  )
}

/** A small copy of this environment for each pull request, so that people can try the change. */
export function PreviewsPanel({ environment }: { environment: Environment }) {
  const path = `/environments/${environment.id}/previews`
  const { answer, set, refresh } = useLoaded(path, PreviewsSchema)
  const active = answer?.ok === true && (answer.data.rule.on || answer.data.previews.length > 0)
  usePoll(async (signal) => ({ done: false, changed: await refresh(signal) }), {
    intervalMs: 5000,
    maxMs: 15_000,
    enabled: active
  })

  return (
    <Panel
      title="Copies for pull requests"
      description={`Each open pull request, or merge request, gets a small ${environment.name} of its own, with an empty database, and an address on GitHub to try it. It goes away when the pull request is closed.`}
    >
      {!answer ? <Skeleton className="h-16" /> : null}
      {answer && !answer.ok ? <ErrorState failure={answer} /> : null}
      {answer?.ok ? (
        <>
          {answer.data.previews.length ? (
            <PreviewList
              previews={answer.data.previews}
              projectId={environment.project_id}
              canDeploy={may(environment, 'deploy')}
              onChange={() => void refresh(new AbortController().signal)}
            />
          ) : null}
          <RuleForm key={JSON.stringify(answer.data.rule)} environment={environment} data={answer.data} onSaved={set} />
        </>
      ) : null}
    </Panel>
  )
}

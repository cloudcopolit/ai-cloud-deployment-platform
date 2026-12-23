'use client'

import Link from 'next/link'
import { useCallback, useState } from 'react'

import { Field, Option } from '@/components/app/field'
import { SaveBar } from '@/components/app/save-bar'
import { EmptyState, ErrorState, Notice } from '@/components/app/states'
import { StatusBadge } from '@/components/app/status-badge'
import { Time } from '@/components/app/time'
import { Panel } from '@/components/deployments/panel'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Select } from '@/components/ui/select'
import { apiFetch } from '@/lib/api/client'
import type { ApiFailure } from '@/lib/api/result'
import {
  DELIVERY_APPROVALS,
  DeliveryOverviewSchema,
  DeliverySchema,
  type Delivery,
  type DeliveryOverview,
  type DeliveryRule
} from '@/lib/api/schemas'
import { APPROVALS, checkNames, deliveryStatus } from '@/lib/deployments/delivery'
import { shortSha } from '@/lib/format'
import { HOSTS } from '@/lib/hosts'
import { usePoll } from '@/lib/use-poll'

function CommitRow({ delivery: d, projectId }: { delivery: Delivery; projectId: string }) {
  const { label, tone } = deliveryStatus(d)
  const href = d.deployment_id
    ? `/projects/${projectId}/deployments/${d.deployment_id}`
    : d.analysis_id
      ? `/projects/${projectId}/repositories/${d.repository_id}/analyses/${d.analysis_id}`
      : null
  return (
    <li className="flex flex-wrap items-start gap-x-3 gap-y-1.5 py-3 first:pt-0 last:pb-0">
      <div className="min-w-0 basis-full sm:flex-1 sm:basis-0">
        <p className="truncate text-sm">
          <span className="font-mono text-muted-foreground">{shortSha(d.commit_sha)}</span> {d.commit_message}
        </p>
        <p className="text-xs text-muted-foreground">
          {d.automatic ? `Pushed to ${d.branch}` : `Newest of ${d.branch}, asked for by hand`} · <Time at={d.created_at} />
        </p>
        {d.reason ? <p className="mt-1 text-xs break-words">{d.reason}</p> : null}
      </div>
      <StatusBadge label={label} tone={tone} moving={!d.terminal && d.deployment_status !== 'AWAITING_APPROVAL'} />
      {href ? (
        <Link href={href} className="text-sm underline underline-offset-4">
          {d.deployment_id ? 'Deployment' : 'Analysis'}
          <span className="sr-only"> of {shortSha(d.commit_sha)}</span>
        </Link>
      ) : null}
    </li>
  )
}

const NAMES: Record<keyof DeliveryRule, string> = {
  on_push: 'deploying every push',
  branch: 'branch',
  wait_for_checks: 'waiting for checks',
  required_checks: 'names of the checks',
  approval: 'who approves',
  undo_failed: 'going back by itself',
  show_in_repository: 'showing it at the repository'
}

function RuleForm({
  overview,
  environmentName,
  disabled,
  state,
  onSave
}: {
  overview: DeliveryOverview
  environmentName: string
  disabled: boolean
  state: 'editing' | 'saving' | 'saved' | 'failed'
  onSave: (rule: DeliveryRule) => void
}) {
  const [rule, setRule] = useState(overview.rule)
  const [checks, setChecks] = useState(overview.rule.required_checks.join(', '))
  const set = (change: Partial<DeliveryRule>) => setRule((old) => ({ ...old, ...change }))
  const host = HOSTS[overview.host ?? 'GITHUB'].name
  const branch = rule.branch ?? overview.branches[0] ?? 'main'
  // a branch that was deleted stays visible until somebody chooses another one
  const branches = overview.branches.includes(branch) ? overview.branches : [branch, ...overview.branches]

  const wanted: DeliveryRule = { ...rule, branch, required_checks: rule.wait_for_checks ? checkNames(checks) : [] }
  const saved = { ...overview.rule, branch: overview.rule.branch ?? branch }
  const changed = (Object.keys(NAMES) as (keyof DeliveryRule)[])
    .filter((name) => JSON.stringify(wanted[name]) !== JSON.stringify(saved[name]))
    .map((name) => NAMES[name])

  return (
    <form
      className="space-y-4"
      onSubmit={(event) => {
        event.preventDefault()
        onSave(wanted)
      }}
    >
      <Option
        title={`Deploy every push to ${environmentName}`}
        text={
          overview.has_webhook
            ? `${host} tells CloudPilot about a push at once.`
            : `CloudPilot looks at the branch every five minutes. ${overview.host === 'GITLAB' ? 'With more rights for your GitLab account, on the page of the team,' : 'With the GitHub App'} it knows at once.`
        }
        checked={rule.on_push}
        disabled={disabled}
        onChange={(on_push) => set({ on_push })}
      />
      <Field label="Branch">
        {(control) => (
          <Select {...control} value={branch} disabled={disabled} onChange={(event) => set({ branch: event.target.value })}>
            {branches.map((name) => (
              <option key={name} value={name}>
                {name}
              </option>
            ))}
          </Select>
        )}
      </Field>
      <Option
        title="Wait for the repository's own checks"
        text="GitHub Actions, GitLab CI and other tools have to pass before anything is built. Your tests stay in your repository."
        checked={rule.wait_for_checks}
        disabled={disabled}
        onChange={(wait_for_checks) => set({ wait_for_checks })}
      />
      {rule.wait_for_checks ? (
        <Field label="Checks that must pass" hint="Names with commas between them. Empty: all of them.">
          {(control) => (
            <Input
              {...control}
              value={checks}
              placeholder="tests, lint"
              disabled={disabled}
              onChange={(event) => setChecks(event.target.value)}
            />
          )}
        </Field>
      ) : null}
      <fieldset className="space-y-2" disabled={disabled}>
        <legend className="text-sm font-medium">Who approves the plan</legend>
        {DELIVERY_APPROVALS.map((approval) => (
          <label key={approval} className="flex min-h-6 items-start gap-2.5 text-sm">
            <input
              type="radio"
              name="approval"
              className="mt-0.5 size-4 shrink-0 accent-primary"
              checked={rule.approval === approval}
              onChange={() => set({ approval })}
            />
            <span>
              {APPROVALS[approval].title}
              <span className="block text-xs text-muted-foreground">{APPROVALS[approval].text}</span>
            </span>
          </label>
        ))}
      </fieldset>
      <Option
        title="Go back by itself when a new version does not answer"
        text="If the health check fails, the release before comes back. The database keeps its data and structure."
        checked={rule.undo_failed}
        disabled={disabled}
        onChange={(undo_failed) => set({ undo_failed })}
      />
      <Option
        title={`Show deployments on ${host}`}
        text={
          overview.host === 'GITLAB'
            ? 'Needs a GitLab account that was connected with the right to write. Without it, nothing is shown there.'
            : 'Needs the GitHub App with the right to write deployments. Without it, nothing is shown there.'
        }
        checked={rule.show_in_repository}
        disabled={disabled}
        onChange={(show_in_repository) => set({ show_in_repository })}
      />
      {overview.approved_by ? (
        <p className="text-xs text-muted-foreground">
          Allowed in advance by {overview.approved_by}. The permission ends when they are no longer an admin.
        </p>
      ) : null}
      <SaveBar
        changed={changed}
        state={state}
        said="Saved. It counts from the next push."
        onDiscard={() => {
          setRule(overview.rule)
          setChecks(overview.rule.required_checks.join(', '))
        }}
      />
    </form>
  )
}

/** What happens to new code: the rule of the environment, and the latest commits. */
export function DeliveryPanel({
  projectId,
  environmentId,
  environmentName,
  initial,
  canAdmin,
  canDeploy
}: {
  projectId: string
  environmentId: string
  environmentName: string
  initial: DeliveryOverview
  canAdmin: boolean
  canDeploy: boolean
}) {
  const [overview, setOverview] = useState(initial)
  const [busy, setBusy] = useState(false)
  const [failure, setFailure] = useState<ApiFailure | null>(null)
  const [state, setState] = useState<'editing' | 'saving' | 'saved' | 'failed'>('editing')
  const path = `/environments/${environmentId}`
  const moving = overview.recent.some((d) => !d.terminal)

  const refresh = useCallback(
    async (signal: AbortSignal) => {
      const latest = await apiFetch(`${path}/delivery`, DeliveryOverviewSchema, { signal })
      if (!latest.ok) return { done: false, changed: false }
      const changed = JSON.stringify(latest.data.recent) !== JSON.stringify(overview.recent)
      if (changed) setOverview(latest.data)
      return { done: false, changed }
    },
    [path, overview.recent]
  )
  usePoll(refresh, { enabled: moving || overview.rule.on_push, maxMs: moving ? 6000 : 30_000 })

  async function save(rule: DeliveryRule) {
    setBusy(true)
    setFailure(null)
    setState('saving')
    const result = await apiFetch(`${path}/delivery`, DeliveryOverviewSchema, { method: 'PUT', body: rule })
    setBusy(false)
    setState(result.ok ? 'saved' : 'failed')
    if (!result.ok) return setFailure(result)
    setOverview(result.data)
  }

  async function deployNewest() {
    setBusy(true)
    setFailure(null)
    const started = await apiFetch(`${path}/deliveries`, DeliverySchema, { method: 'POST' })
    setBusy(false)
    if (!started.ok) return setFailure(started)
    setOverview((old) => ({ ...old, recent: [started.data, ...old.recent] }))
  }

  if (!overview.repository)
    return (
      <EmptyState title="Deploy this environment once first">
        After that, new code follows the design you approved, and you decide here what may go live by itself.
      </EmptyState>
    )

  return (
    <div className="grid gap-6 wide:grid-cols-[minmax(0,1fr)_28rem]">
      <Panel
        title="Latest commits"
        description={`From ${overview.repository}`}
        actions={
          canDeploy ? (
            <Button type="button" variant="outline" size="sm" disabled={busy} onClick={() => void deployNewest()}>
              Deploy the newest commit
            </Button>
          ) : null
        }
      >
        {failure ? <ErrorState failure={failure} /> : null}
        {overview.recent.length ? (
          <ul className="divide-y">
            {overview.recent.map((delivery) => (
              <CommitRow key={delivery.id} delivery={delivery} projectId={projectId} />
            ))}
          </ul>
        ) : (
          <p className="text-sm text-muted-foreground">
            No commit has come this way yet. Releases you plan yourself are on the overview.
          </p>
        )}
      </Panel>
      <Panel title="What happens to new code">
        {canAdmin ? null : <Notice title="Only admins and owners of the team can change this." />}
        <RuleForm
          key={JSON.stringify(overview.rule)}
          overview={overview}
          environmentName={environmentName}
          disabled={!canAdmin || busy}
          state={state}
          onSave={(rule) => void save(rule)}
        />
      </Panel>
    </div>
  )
}

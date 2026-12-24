'use client'

import { zodResolver } from '@hookform/resolvers/zod'
import { useState } from 'react'
import { useForm, useWatch } from 'react-hook-form'
import { Loader2, Trash2 } from 'lucide-react'
import { toast } from 'sonner'
import { z } from 'zod'

import { Combobox } from '@/components/app/combobox'
import { ConfirmAction } from '@/components/app/confirm-action'
import { DataTable } from '@/components/app/data-table'
import { Disclosure } from '@/components/app/disclosure'
import { CheckboxField, Field } from '@/components/app/field'
import { Money, MoneyChange } from '@/components/app/money'
import { Person } from '@/components/app/person'
import { SaveBar } from '@/components/app/save-bar'
import { SearchField } from '@/components/app/search-field'
import { EmptyState, ErrorState, Notice } from '@/components/app/states'
import { JobBadge, StatusBadge } from '@/components/app/status-badge'
import { StepProgress } from '@/components/app/step-progress'
import { Time } from '@/components/app/time'
import { EnvironmentBadge } from '@/components/deployments/badges'
import { DecisionPanel } from '@/components/deployments/decision-panel'
import { DangerousChanges, RoutineChanges } from '@/components/deployments/plan-changes'
import { LogLines } from '@/components/observe/log-lines'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Select } from '@/components/ui/select'
import { Skeleton } from '@/components/ui/skeleton'
import { Tooltip } from '@/components/ui/tooltip'
import { groupChanges } from '@/lib/deployments/changes'
import { useRemoteSearch } from '@/lib/use-remote-search'
import { Section } from '@/components/app/section'
import { NOW, PEOPLE, logs, plan } from '../_data/examples'

const wait = (ms: number) => new Promise<void>((done) => setTimeout(done, ms))

function Case({ name, children }: { name: string; children: React.ReactNode }) {
  return (
    <div className="space-y-2">
      <p className="text-xs text-muted-foreground">{name}</p>
      <div className="flex flex-wrap items-center gap-2 text-sm">{children}</div>
    </div>
  )
}

export function ButtonsAndConfirmations() {
  return (
    <Section id="buttons" title="Buttons and confirmations">
      <div className="grid gap-6 rounded-xl border p-4 md:grid-cols-2 xl:grid-cols-3">
        <Case name="One main action for each page">
          <Button>Read the plan</Button>
          <Button variant="outline">Roll back…</Button>
          <Button variant="ghost">Cancel</Button>
        </Case>
        <Case name="Working, and not possible">
          <Button disabled>
            <Loader2 className="animate-spin" aria-hidden /> Approving…
          </Button>
          <Button variant="outline" disabled>
            Approve
          </Button>
        </Case>
        <Case name="Only an icon: with a name on hover and focus">
          <Tooltip text="Delete this variable">
            <Button variant="ghost" size="icon" aria-label="Delete this variable">
              <Trash2 aria-hidden />
            </Button>
          </Tooltip>
        </Case>
        <Case name="Asks: can be undone with some work">
          <ConfirmAction
            strength="ask"
            title="Revoke the token ci-release?"
            consequences={
              <p>Pipelines that use it stop working at once. A revoked token cannot come back; you can make a new one.</p>
            }
            confirm="Revoke the token"
            working="Revoking…"
            onConfirm={() => wait(700)}
          >
            <Button variant="destructive">Revoke…</Button>
          </ConfirmAction>
        </Case>
        <Case name="Asks for a reason: somebody will read it">
          <ConfirmAction
            strength="reason"
            title="Reject this plan"
            consequences={<p>Nothing is changed. The person who asked sees your reason.</p>}
            reasonLabel="Why?"
            cancel="Go back"
            confirm="Reject"
            working="Rejecting…"
            onConfirm={() => wait(700)}
          >
            <Button variant="outline">Reject…</Button>
          </ConfirmAction>
        </Case>
        <Case name="Asks for the name: cannot be undone (this one fails)">
          <ConfirmAction
            strength="type"
            phrase="production"
            title="Destroy production?"
            consequences={
              <>
                <p>The application, its address and everything in the cache are deleted. Visitors see an error.</p>
                <p>One last copy of the database stays in your AWS account.</p>
              </>
            }
            confirm="Destroy it"
            working="Starting…"
            onConfirm={async () => {
              await wait(700)
              return 'A deployment is running here. Wait until it ends, then try again.'
            }}
          >
            <Button variant="destructive">Destroy…</Button>
          </ConfirmAction>
        </Case>
      </div>
    </Section>
  )
}

const REPOSITORIES = [
  'bookshop',
  'bookshop-search',
  'invoices',
  'landing',
  'mailer',
  'admin',
  'reports',
  'mobile-api',
  'design-tokens',
  'infra-notes',
  'old-shop',
  'loyalty',
  'gift-cards',
  'warehouse'
].map((name, i) => ({
  value: name,
  label: `nile-books/${name}`,
  detail: i % 3 === 0 ? 'private' : 'public',
  blocked: name === 'old-shop' ? 'Archived on GitHub, so it cannot be connected' : undefined
}))

export function Choices() {
  const [repository, setRepository] = useState<string | null>(null)
  return (
    <Section id="choices" title="Choices" aside="Up to 11 options: the browser's own list. From 12: with a search">
      <div className="grid gap-6 rounded-xl border p-4 md:grid-cols-3">
        <Field label="Region" hint="Where the application runs.">
          {(control) => (
            <Select {...control} defaultValue="eu-west-1">
              <option value="eu-west-1">Ireland (eu-west-1)</option>
              <option value="eu-central-1">Frankfurt (eu-central-1)</option>
              <option value="us-east-1">Virginia (us-east-1)</option>
            </Select>
          )}
        </Field>
        <Field label="Repository" hint="Only what the GitHub App may read.">
          {(control) => (
            <Combobox
              {...control}
              options={REPOSITORIES}
              value={repository}
              onChange={setRepository}
              placeholder="Choose a repository"
              noun="repositories"
            />
          )}
        </Field>
        <Field label="Server" error="Choose a server that is connected.">
          {(control) => (
            <Select {...control} defaultValue="">
              <option value="">Choose a server</option>
              <option>cairo-1</option>
            </Select>
          )}
        </Field>
      </div>
    </Section>
  )
}

const GUIDE = [
  'Connect an AWS account',
  'Approve a plan',
  'Roll back a release',
  'Add a variable',
  'Watch logs and metrics',
  'Use your own server',
  'Use your own domain'
]

export function SearchDemo() {
  const [filter, setFilter] = useState('')
  const remote = useRemoteSearch(async (query, signal) => {
    await wait(600)
    if (signal.aborted) return []
    if (query === 'fail') throw new Error('example')
    return GUIDE.filter((title) => title.toLowerCase().includes(query.toLowerCase()))
  })
  const shown = REPOSITORIES.filter((r) => r.label.includes(filter.trim().toLowerCase()))
  const words = { idle: '', asking: 'Searching…', done: `${remote.results.length} found`, failed: '' }[remote.state]
  return (
    <Section id="search" title="Search">
      <div className="grid gap-6 md:grid-cols-2">
        <div className="space-y-3 rounded-xl border p-4">
          <p className="text-sm text-muted-foreground">Filter: narrows what is on the page, at once.</p>
          <SearchField
            kind="filter"
            noun="repositories"
            value={filter}
            onChange={setFilter}
            status={`${shown.length} of ${REPOSITORIES.length}`}
          />
          <ul className="text-sm">
            {shown.slice(0, 4).map((r) => (
              <li key={r.value} className="py-0.5">
                {r.label}
              </li>
            ))}
            {shown.length > 4 ? <li className="text-muted-foreground">and {shown.length - 4} more</li> : null}
          </ul>
        </div>
        <div className="space-y-3 rounded-xl border p-4">
          <p className="text-sm text-muted-foreground">
            Search: asks the server after a pause; an older question is cancelled. Write “fail” to see it fail.
          </p>
          <SearchField
            kind="search"
            noun="the guide"
            value={remote.query}
            onChange={remote.change}
            busy={remote.state === 'asking'}
            status={words}
          />
          {remote.state === 'failed' ? (
            <p role="alert" className="flex items-center gap-3 text-sm text-destructive">
              The search does not answer.
              <Button size="sm" variant="outline" onClick={remote.again}>
                Try again
              </Button>
            </p>
          ) : (
            <ul className={remote.state === 'asking' ? 'text-sm opacity-60' : 'text-sm'}>
              {remote.results.map((title) => (
                <li key={title} className="py-0.5">
                  {title}
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>
    </Section>
  )
}

const SizeForm = z.object({
  copies: z.coerce.number().int().min(1, 'At least one copy.').max(20, 'At most 20 copies. Ask us for more.'),
  budget: z.coerce.number().min(1, 'Write an amount in dollars.'),
  note: z.string().max(200),
  watch: z.boolean()
})
const NAMES = { copies: 'copies', budget: 'budget', note: 'note', watch: 'check from outside' } as const

export function FormDemo() {
  const [state, setState] = useState<'editing' | 'saving' | 'saved' | 'failed'>('editing')
  const form = useForm({
    resolver: zodResolver(SizeForm),
    defaultValues: { copies: 2 as unknown, budget: 200 as unknown, note: '', watch: true },
    mode: 'onTouched'
  })
  const { errors, dirtyFields } = form.formState
  const changed = (Object.keys(dirtyFields) as (keyof typeof NAMES)[]).map((name) => NAMES[name])
  const note = useWatch({ control: form.control, name: 'note' })
  return (
    <Section id="forms" title="Forms" aside="Change something to see what is not saved">
      <form
        noValidate
        className="space-y-5 rounded-xl border p-4"
        onChange={() => setState('editing')}
        onSubmit={form.handleSubmit(async () => {
          setState('saving')
          await wait(800)
          form.reset(form.getValues())
          setState('saved')
        })}
      >
        <div className="grid gap-5 md:grid-cols-2">
          <Field label="Copies" hint="How many run at the same time." error={errors.copies?.message}>
            {(control) => <Input {...control} inputMode="numeric" {...form.register('copies')} />}
          </Field>
          <Field label="Budget in dollars a month" hint="A plan above it is stopped." error={errors.budget?.message}>
            {(control) => <Input {...control} inputMode="decimal" {...form.register('budget')} />}
          </Field>
          <Field label="Note" optional hint={`${note.length} of 200 letters`} error={errors.note?.message}>
            {(control) => <Input {...control} {...form.register('note')} />}
          </Field>
          <div className="space-y-2 self-center">
            <CheckboxField {...form.register('watch')}>
              Open the address once a minute and tell us when it does not answer
            </CheckboxField>
            <CheckboxField disabled className="text-muted-foreground">
              Needs a paid plan:{' '}
              <a href="#forms" className="underline">
                see plans
              </a>
            </CheckboxField>
          </div>
        </div>
        <SaveBar changed={changed} state={state} onDiscard={() => form.reset()} />
      </form>
    </Section>
  )
}

export function Words() {
  return (
    <Section id="facts" title="States, people, moments, money">
      <div className="grid gap-6 rounded-xl border p-4 md:grid-cols-2">
        <Case name="One badge: word, shape, color">
          <StatusBadge tone="ok" label="Healthy" />
          <StatusBadge tone="info" label="Deploying" moving />
          <StatusBadge tone="warn" label="Waiting for approval" />
          <StatusBadge tone="bad" label="Failed" />
          <StatusBadge tone="muted" label="Not watched" />
          <JobBadge status="CANCELLED" />
        </Case>
        <Case name="Environments: production is filled">
          <EnvironmentBadge name="production" size="production" />
          <EnvironmentBadge name="live" size="production" />
          <EnvironmentBadge name="staging" size="staging" />
          <EnvironmentBadge name="mariam-dev" size="development" />
        </Case>
        <Case name="Who: a person, a token of a person, a rule, somebody who left, CloudPilot">
          {Object.entries(PEOPLE).map(([key, actor]) => (
            <Person key={key} actor={actor} />
          ))}
        </Case>
        <Case name="When: in lists, in decisions, both">
          <Time at="2026-12-23T04:18:00Z" />
          <span className="text-muted-foreground">·</span>
          <Time at="2026-12-23T04:18:00Z" show="exact" />
          <span className="text-muted-foreground">·</span>
          <Time at="2026-12-21T09:02:00Z" show="both" />
        </Case>
        <Case name="Money and its change">
          <Money usd={148.6} per="month" />
          <MoneyChange usd={23.36} />
          <MoneyChange usd={-9} />
          <MoneyChange usd={0} />
          <Money usd={null} />
        </Case>
        <Case name="Progress: steps that are known, or only that it works">
          <div className="w-full max-w-xs">
            <StepProgress label="Example" steps={['done', 'done', 'running', 'waiting', 'waiting']} />
          </div>
          <span role="status" className="inline-flex items-center gap-2 text-sm">
            <Loader2 className="size-4 animate-spin text-info" aria-hidden /> Building, for 2 min 14 s
          </span>
        </Case>
      </div>
    </Section>
  )
}

export function StatesDemo() {
  return (
    <Section id="states" title="Loading, empty, failed, told">
      <div className="grid gap-4 md:grid-cols-2">
        <div role="status" className="space-y-3 rounded-xl border p-4">
          <span className="sr-only">Loading</span>
          <Skeleton className="h-5 w-40" />
          <Skeleton className="h-4 w-full" />
          <Skeleton className="h-4 w-3/4" />
        </div>
        <EmptyState title="No alerts yet" action={<Button variant="outline">Turn alerts on</Button>}>
          When something is wrong, it appears here and in the channels you choose.
        </EmptyState>
        <ErrorState
          failure={{
            ok: false,
            kind: 'refused',
            status: 409,
            code: 'DEPLOYMENT_RUNNING',
            message: 'Another deployment is running here. Wait until it ends.'
          }}
          action={<Button variant="outline">Open it</Button>}
        />
        <div className="space-y-3">
          <Notice tone="warning" title="2 settings are not live yet">
            The next release takes them along: cache size, copies.
          </Notice>
          <div className="flex flex-wrap gap-2">
            <Button variant="outline" onClick={() => toast.success('The invitation was sent to mona@example.com.')}>
              Show a toast: worked
            </Button>
            <Button
              variant="outline"
              onClick={() =>
                toast.error('The release to staging failed.', { action: { label: 'Look', onClick: () => undefined } })
              }
            >
              Show a toast: failed
            </Button>
          </div>
          <p className="text-xs text-muted-foreground">
            A toast tells about something away from where you look. Errors of a form stay at the form.
          </p>
        </div>
      </div>
    </Section>
  )
}

export function Tables() {
  return (
    <Section id="tables" title="Table and details" aside="On a phone, each row becomes a block with labels">
      <DataTable
        caption="API tokens"
        rows={[
          { name: 'ci-release', may: 'Deploy to staging', used: '2026-12-23T03:50:00Z', by: PEOPLE.mariam },
          { name: 'laptop', may: 'Everything Omar may do', used: '2026-12-19T12:00:00Z', by: PEOPLE.you }
        ]}
        rowKey={(row) => row.name}
        empty={null}
        sort={{ id: 'used', down: true }}
        columns={[
          {
            id: 'name',
            header: 'Token',
            lead: true,
            by: (r) => r.name,
            cell: (r) => <span className="font-medium">{r.name}</span>
          },
          { id: 'may', header: 'May', cell: (r) => r.may },
          { id: 'by', header: 'Belongs to', by: (r) => r.by.name, cell: (r) => <Person actor={r.by} /> },
          { id: 'used', header: 'Last used', by: (r) => r.used, cell: (r) => <Time at={r.used} /> }
        ]}
      />
      <Disclosure title="What a token may never do" count="3 things">
        <ul className="list-disc ps-6 text-sm">
          <li>Approve a plan its owner asked for, where a second person is needed</li>
          <li>Read the value of a secret</li>
          <li>Make another token</li>
        </ul>
      </Disclosure>
    </Section>
  )
}

const APPROVAL = { id: 'x', by: PEOPLE.you, decided_at: NOW, plan_hash: plan.plan_hash, consumed_at: null }

export function DecisionStates() {
  const changes = groupChanges(plan.plan_summary?.resources ?? [], plan.access)
  const calm = { ...changes, dangerous: [], routine: [], exposed: [] }
  const same = { changes, decide: () => wait(600), start: () => wait(600) }
  const staging = { ...plan.environment, name: 'staging', size: 'staging' as const }
  return (
    <Section id="decisions" title="A decision, in its states">
      <div className="grid items-start gap-4 sm:grid-cols-[repeat(auto-fill,minmax(21rem,1fr))]">
        <DecisionPanel {...same} deployment={plan} />
        <DecisionPanel {...same} changes={calm} deployment={{ ...plan, environment: staging, your_decision: 'not_allowed' }} />
        <DecisionPanel
          {...same}
          deployment={{
            ...plan,
            environment: { ...plan.environment, name: 'production-eu' },
            requested_by: PEOPLE.you,
            your_decision: 'second_person'
          }}
        />
        <DecisionPanel
          {...same}
          deployment={{
            ...plan,
            approval: { ...APPROVAL, status: 'APPROVED', reason: null, expires_at: '2026-12-24T04:25:00Z' }
          }}
        />
        <DecisionPanel
          {...same}
          deployment={{
            ...plan,
            approval: {
              ...APPROVAL,
              status: 'REJECTED',
              reason: 'The queue of the mailer lives in this cache. Empty it first.',
              expires_at: null
            }
          }}
        />
      </div>
    </Section>
  )
}

export function Dangers() {
  const changes = groupChanges(plan.plan_summary?.resources ?? [], plan.access)
  return (
    <Section id="dangers" title="What a plan removes and replaces">
      <DangerousChanges changes={changes.dangerous} />
      <RoutineChanges changes={changes.routine} />
    </Section>
  )
}

/** As many as a busy service writes in some minutes. */
const MANY_LINES = Array.from({ length: 300 }, (_, i) =>
  logs.map((one, k) => ({ ...one, at: new Date(Date.parse(logs[0].at) + (i * logs.length + k) * 1000).toISOString() }))
).flat()

export function Logs() {
  const [wrap, setWrap] = useState(true)
  return (
    <Section id="logs" title="Log lines">
      <div className="space-y-3">
        <CheckboxField checked={wrap} onChange={(event) => setWrap(event.target.checked)}>
          Wrap long lines
        </CheckboxField>
        <div className="grid gap-4 xl:grid-cols-2">
          <LogLines label="Log lines of all services" lines={logs} wrap={wrap} className="h-72" />
          <LogLines label={`${MANY_LINES.length} log lines`} lines={MANY_LINES} wrap={wrap} className="h-72" />
        </div>
      </div>
    </Section>
  )
}

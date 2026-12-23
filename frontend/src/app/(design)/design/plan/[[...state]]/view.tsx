'use client'

import { useState } from 'react'
import { ArrowDown, Check, Globe, X } from 'lucide-react'
import { toast } from 'sonner'

import { Cell, Cells } from '@/components/app/cells'
import { DataTable } from '@/components/app/data-table'
import { Disclosure } from '@/components/app/disclosure'
import { Money, MoneyChange } from '@/components/app/money'
import { Person, type Actor } from '@/components/app/person'
import { StepProgress, type StepState } from '@/components/app/step-progress'
import { Time } from '@/components/app/time'
import { DeploymentBadge } from '@/components/deployments/badges'
import { DecisionPanel, type Decide } from '@/components/deployments/decision-panel'
import { ChangeList, DangerousChanges, RoutineChanges } from '@/components/deployments/plan-changes'
import { countChanges, groupChanges, planSentence } from '@/lib/deployments/changes'
import { visibleSteps } from '@/lib/deployments/status'
import { shortSha } from '@/lib/format'
import { ProductionBand, Section } from '../../_components/parts'
import { NOW, YOU, facts, plan } from '../../_data/examples'
import type { Deployment } from '../../_data/proposed'

const APPROVED = { id: 'x', approved_by: null, reason: null, decided_at: NOW, plan_hash: plan.plan_hash, expires_at: '2026-12-24T04:25:00Z', consumed_at: null, status: 'APPROVED' }

/** The same plan in the situations the page has to explain. */
function example(state: string): { deployment: Deployment; requestedBy: Actor; decidedBy: Actor | null } {
  const mariam = facts.requested_by
  if (state === 'approved') return { deployment: { ...plan, approval: APPROVED }, requestedBy: mariam, decidedBy: YOU }
  if (state === 'rejected')
    return {
      deployment: { ...plan, approval: { ...APPROVED, status: 'REJECTED', expires_at: null, reason: 'The queue of the mailer lives in this cache. Empty it first.' } },
      requestedBy: mariam,
      decidedBy: YOU
    }
  if (state === 'viewer') return { deployment: { ...plan, permissions: ['view', 'details'] }, requestedBy: mariam, decidedBy: null }
  if (state === 'second')
    return {
      deployment: {
        ...plan,
        steps: plan.steps.map((step) =>
          step.step_type === 'APPROVAL' ? { ...step, output_data: { needs_a_person: 'You asked for this release, so somebody else has to approve it.' } } : step
        )
      },
      requestedBy: YOU,
      decidedBy: null
    }
  if (state === 'safe')
    return {
      deployment: {
        ...plan,
        plan_summary: plan.plan_summary && { ...plan.plan_summary, resources: plan.plan_summary.resources.filter((r) => !/cache|mailer/.test(r.address)) }
      },
      requestedBy: mariam,
      decidedBy: null
    }
  return { deployment: plan, requestedBy: mariam, decidedBy: null }
}

const STEP: Record<string, StepState> = { SUCCESS: 'done', SKIPPED: 'done', FAILED: 'failed', RUNNING: 'running' }

function Exposed({ deployment: d }: { deployment: Deployment }) {
  return (
    <div className="flex gap-3 rounded-xl border p-4">
      <Globe className="mt-0.5 size-5 shrink-0 text-muted-foreground" aria-hidden />
      <div className="min-w-0 space-y-1">
        <p className="text-base">
          Everybody can open <span dir="ltr" className="font-mono text-[0.9375rem]">https://{d.domain}</span>. This plan adds a path to it:
        </p>
        <ul className="text-sm text-muted-foreground">
          {d.services.filter((service) => service.path && service.name === 'search').map((service) => (
            <li key={service.name}>
              <code dir="ltr" className="font-mono text-foreground">{service.path}</code> leads to the service {service.name}
            </li>
          ))}
        </ul>
        <p className="text-sm text-muted-foreground">Services, database and cache accept no connection from the internet.</p>
      </div>
    </div>
  )
}

function Price({ deployment: d }: { deployment: Deployment }) {
  const cost = d.cost_estimate
  if (!cost) return null
  return (
    <div className="space-y-3">
      <p className="text-base">
        <Money usd={cost.monthly_total} className="font-semibold" /> a month, paid to AWS. That is <MoneyChange usd={cost.monthly_change} /> compared with now,
        and within your budget of <Money usd={d.monthly_budget_usd} />.
      </p>
      <Disclosure title="How it adds up" count={`${cost.lines.length} parts`}>
        <DataTable
          caption="Parts of the price"
          rows={cost.lines}
          rowKey={(line) => line.item}
          empty={null}
          columns={[
            { id: 'item', header: 'Part', lead: true, cell: (line) => <span className="font-medium">{line.item}</span> },
            { id: 'basis', header: 'Calculated from', cell: (line) => <span className="text-muted-foreground">{line.basis}</span> },
            { id: 'usd', header: 'A month', align: 'end', cell: (line) => <Money usd={line.monthly_usd} /> }
          ]}
        />
        <p className="pt-2 text-xs text-muted-foreground">AWS price list as of {cost.pricing_as_of}, 730 hours a month. Traffic above the free tier is extra.</p>
      </Disclosure>
    </div>
  )
}

function Rules({ deployment: d }: { deployment: Deployment }) {
  const rules = d.policy_results ?? []
  const broken = rules.filter((rule) => !rule.passed)
  const list = (shown: typeof rules) => (
    <ul className="space-y-1.5 text-sm">
      {shown.map((rule) => {
        const Mark = rule.passed ? Check : X
        return (
          <li key={rule.id} className="flex gap-2">
            <Mark className={rule.passed ? 'mt-0.5 size-4 shrink-0 text-success' : 'mt-0.5 size-4 shrink-0 text-destructive'} aria-hidden />
            <span><span className="sr-only">{rule.passed ? 'Kept: ' : 'Broken: '}</span>{rule.message}</span>
          </li>
        )
      })}
    </ul>
  )
  return (
    <div className="space-y-2">
      <p className="text-base">{broken.length ? `${broken.length} of ${rules.length} rules are broken. The plan cannot be approved.` : `All ${rules.length} rules are kept.`}</p>
      {broken.length ? list(broken) : null}
      <Disclosure title="Every rule">{list(rules)}</Disclosure>
    </div>
  )
}

export function PlanView({ state }: { state: string }) {
  // another example starts from the beginning
  return <PlanDocument key={state} {...example(state)} />
}

function PlanDocument({ deployment, requestedBy, decidedBy }: ReturnType<typeof example>) {
  const [d, setD] = useState(deployment)
  const [by, setBy] = useState(decidedBy)
  const changes = groupChanges(d.plan_summary?.resources ?? [], d.access)
  const counts = countChanges(changes)
  const steps = visibleSteps(d.steps)
  const production = d.environment.size === 'production'
  const open = d.approval === null

  const decide: Decide = async (decision, reason) => {
    setD((before) => ({ ...before, approval: { ...APPROVED, status: decision, reason, expires_at: decision === 'APPROVED' ? APPROVED.expires_at : null } }))
    setBy(YOU)
  }
  const start = async () => {
    toast.success('Example only: a real page starts the deployment here.')
  }

  const sections = [
    changes.dangerous.length || changes.routine.length
      ? {
          id: 'danger',
          title: 'Removed and replaced',
          body: (
            <div className="space-y-2">
              {changes.dangerous.length ? <DangerousChanges changes={changes.dangerous} because={facts.because} /> : <p className="text-base">Nothing that people would notice.</p>}
              <RoutineChanges changes={changes.routine} />
            </div>
          )
        }
      : null,
    changes.exposed.length ? { id: 'exposed', title: 'Open to the internet', body: <Exposed deployment={d} /> } : null
  ].filter((section) => section !== null)
  const rest = [
    { id: 'changed', title: 'Changed and new', body: <ChangeList changes={[...changes.exposed, ...changes.changed, ...changes.added]} label="Changed and new resources" /> },
    { id: 'price', title: 'Price', body: <Price deployment={d} /> },
    { id: 'rules', title: 'Rules', body: <Rules deployment={d} /> },
    {
      id: 'who',
      title: 'Who did what',
      body: (
        <div data-needs-api>
          <DataTable
            caption="Audit trail of this plan"
            rows={facts.audit}
            rowKey={(entry) => entry.id}
            empty={null}
            columns={[
              { id: 'action', header: 'What', lead: true, cell: (entry) => <span className="font-medium">{entry.action}</span> },
              { id: 'actor', header: 'Who', cell: (entry) => <Person actor={entry.actor} /> },
              { id: 'at', header: 'When', cell: (entry) => <Time at={entry.at} show="exact" /> },
              { id: 'hash', header: 'Plan', cell: (entry) => <code dir="ltr" className="font-mono text-xs text-muted-foreground">{entry.hash ?? '—'}</code> }
            ]}
          />
        </div>
      )
    }
  ]

  return (
    <article className="space-y-6 max-lg:pb-16">
      {production ? <ProductionBand /> : null}
      <header className="space-y-2">
        <div className="flex flex-wrap items-center gap-3">
          <h1 className="text-2xl font-semibold">
            Release <code dir="ltr" className="font-mono text-[1.375rem]">{shortSha(d.commit_sha)}</code> to {d.environment.name}
          </h1>
          {open ? <DeploymentBadge status={d.status} /> : null}
        </div>
        <p className="max-w-prose text-base">{planSentence(changes)}</p>
      </header>

      <Cells label="About this plan">
        <Cell label="Region" detail="in your AWS account">
          {d.region}
        </Cell>
        <Cell label="Application" detail={<>commit <code dir="ltr" className="font-mono">{shortSha(d.commit_sha)}</code>, promoted from staging</>}>
          Bookshop
        </Cell>
        <Cell label="Requested by" data-needs-api>
          <Person actor={requestedBy} />
        </Cell>
        <Cell label="Requested" detail={<Time at={d.created_at} show="exact" />}>
          <Time at={d.created_at} />
        </Cell>
        <Cell label="Price a month" detail={<><MoneyChange usd={d.cost_estimate?.monthly_change ?? 0} /> with this plan</>}>
          <Money usd={d.cost_estimate?.monthly_total ?? null} />
        </Cell>
        <Cell label="Steps" detail="waits for a decision">
          <StepProgress label="Steps of this deployment" steps={steps.map((step) => STEP[step.status] ?? 'waiting')} />
        </Cell>
      </Cells>

      {/* on a phone the decision comes after the danger and before the details */}
      <div className="grid gap-x-10 gap-y-8 xl:grid-cols-[minmax(0,1fr)_23rem] xl:grid-rows-[auto_1fr]">
        <div className="min-w-0 space-y-8">
          {sections.map((section, i) => (
            <Section key={section.id} id={section.id} number={i + 1} title={section.title}>
              {section.body}
            </Section>
          ))}
        </div>
        <div id="decision" className="scroll-mt-20 xl:col-start-2 xl:row-span-2 xl:row-start-1">
          <div className="xl:sticky xl:top-20">
            <DecisionPanel deployment={d} changes={changes} requestedBy={requestedBy} decidedBy={by} decide={decide} start={start} />
          </div>
        </div>
        <div className="min-w-0 space-y-8">
          {rest.map((section, i) => (
            <Section key={section.id} id={section.id} number={sections.length + i + 1} title={section.title}>
              {section.body}
            </Section>
          ))}
        </div>
      </div>

      {open ? (
        <a
          href="#decision"
          className="fixed inset-x-0 bottom-0 z-20 flex min-h-12 items-center justify-between gap-3 border-t border-border-strong bg-popover px-4 text-sm font-medium lg:hidden print:hidden"
        >
          <span>
            {counts.removed} removed, {counts.replaced} replaced
          </span>
          <span className="inline-flex items-center gap-1 text-primary">
            To the decision <ArrowDown className="size-4" aria-hidden />
          </span>
        </a>
      ) : null}
    </article>
  )
}

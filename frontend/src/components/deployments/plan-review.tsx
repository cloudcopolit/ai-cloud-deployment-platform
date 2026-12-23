import { Check, X } from 'lucide-react'

import { Panel } from '@/components/deployments/panel'
import type { Deployment } from '@/lib/api/schemas'
import { formatUsd } from '@/lib/format'

/** What this plan costs, and what it changes about the bill. */
export function CostPanel({ deployment }: { deployment: Deployment }) {
  const cost = deployment.cost_estimate
  if (!cost) return null
  const change = cost.monthly_change
  const isUpdate = Math.abs(change - cost.monthly_total) > 0.005
  return (
    <Panel title="Price">
      <p className="font-display text-3xl font-semibold">
        {formatUsd(cost.monthly_total)}
        <span className="text-sm font-normal text-muted-foreground"> a month, paid to AWS</span>
      </p>
      <p className="text-sm">
        {!isUpdate
          ? 'Everything in this environment is new.'
          : Math.abs(change) < 0.005
            ? 'This deployment does not change the price.'
            : `This deployment ${change > 0 ? 'adds' : 'saves'} ${formatUsd(Math.abs(change))} a month.`}
        {deployment.monthly_budget_usd ? (
          <span className="text-muted-foreground"> Budget: {formatUsd(deployment.monthly_budget_usd)}.</span>
        ) : null}
      </p>
      <details>
        <summary className="cursor-pointer text-sm text-muted-foreground">How it adds up</summary>
        <ul className="mt-2 divide-y text-sm">
          {cost.lines.map((line) => (
            <li key={line.item} className="flex justify-between gap-3 py-1.5">
              <span className="min-w-0">
                <span className="block">{line.item}</span>
                <span className="block text-xs text-muted-foreground">{line.basis}</span>
              </span>
              <span className="shrink-0 font-mono">{formatUsd(line.monthly_usd)}</span>
            </li>
          ))}
        </ul>
        <p className="mt-2 text-xs text-muted-foreground">
          AWS price list as of {cost.pricing_as_of}, 730 hours a month. Traffic above the free tier is extra.
        </p>
      </details>
    </Panel>
  )
}

export function RulesPanel({ deployment }: { deployment: Deployment }) {
  if (!deployment.policy_results) return null
  return (
    <Panel title="Rules">
      <ul className="space-y-1.5 text-sm">
        {deployment.policy_results.map((check) => (
          <li key={check.id} className="flex items-start gap-2">
            {check.passed ? (
              <Check className="mt-0.5 size-4 shrink-0 text-success" aria-hidden />
            ) : (
              <X className="mt-0.5 size-4 shrink-0 text-destructive" aria-hidden />
            )}
            <span>
              <span className="sr-only">{check.passed ? 'Passed: ' : 'Failed: '}</span>
              {check.message}
            </span>
          </li>
        ))}
      </ul>
    </Panel>
  )
}

const ACTION: Record<string, string> = { create: 'New', update: 'Changed', delete: 'Removed', replace: 'Replaced' }

export function ChangesPanel({ deployment }: { deployment: Deployment }) {
  const plan = deployment.plan_summary
  if (!plan) return null
  return (
    <Panel
      title={deployment.server_name ? `What changes on ${deployment.server_name}` : 'What changes in AWS'}
      description={`${plan.add} new, ${plan.change} changed, ${plan.destroy} removed.${plan.tofu_version ? ` Planned by OpenTofu ${plan.tofu_version}.` : ''}`}
    >
      {plan.resources.length ? (
        <div tabIndex={0} role="group" aria-label="Changed resources" className="max-h-96 overflow-auto rounded-xl border">
          <table className="w-full text-left text-sm">
            <caption className="sr-only">Resources this plan changes</caption>
            <thead className="sticky top-0 bg-muted text-xs text-muted-foreground">
              <tr>
                <th scope="col" className="px-3 py-2 font-medium">
                  Change
                </th>
                <th scope="col" className="px-3 py-2 font-medium">
                  Resource
                </th>
              </tr>
            </thead>
            <tbody className="divide-y">
              {plan.resources.map((resource) => (
                <tr key={resource.address}>
                  <td className="px-3 py-1.5 text-xs">{ACTION[resource.action] ?? resource.action}</td>
                  <td className="px-3 py-1.5 font-mono text-xs break-all">{resource.address}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <p className="text-sm text-muted-foreground">Only the version of the application changes.</p>
      )}
    </Panel>
  )
}

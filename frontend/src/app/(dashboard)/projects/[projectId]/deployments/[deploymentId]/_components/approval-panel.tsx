'use client'

import { useState } from 'react'

import { Panel } from '@/components/deployments/panel'
import { Button } from '@/components/ui/button'
import type { Deployment } from '@/lib/api/schemas'
import { may } from '@/lib/permissions'

type Act = (name: string, path: string, body?: unknown) => Promise<void>

/** Approving and applying in one place. The approval names the plan by its hash. */
export function ApprovalPanel({
  deployment,
  busy,
  act
}: {
  deployment: Deployment
  busy: string | null
  act: Act
}) {
  const [reviewed, setReviewed] = useState(false)
  if (deployment.status !== 'AWAITING_APPROVAL' || !deployment.plan_hash) return null
  const approval = deployment.approval
  const approved = approval?.status === 'APPROVED' && approval.plan_hash === deployment.plan_hash
  const path = `/deployments/${deployment.id}`
  const waits = deployment.steps.find((step) => step.step_type === 'APPROVAL')?.output_data?.needs_a_person

  return (
    <Panel
      title={approved ? 'Approved: deploy when you are ready' : 'Your approval'}
      description="You approve exactly the plan on this page. If anything in it changes, the approval no longer counts."
      className="border-warning/60"
    >
      {typeof waits === 'string' ? <p className="text-sm">{waits}</p> : null}
      {approved && !may(deployment, 'deploy') && !may(deployment, 'approve') ? (
        <p className="text-sm text-muted-foreground">Somebody who may deploy here can start it now.</p>
      ) : !approved && !may(deployment, 'approve') ? (
        <p className="text-sm text-muted-foreground">An approver, admin or owner of the team has to approve this plan.</p>
      ) : approved ? (
        <>
          <p className="text-xs text-muted-foreground">
            Approved {approval.decided_at ? new Date(approval.decided_at).toLocaleString() : ''}
            {approval.expires_at ? `, valid until ${new Date(approval.expires_at).toLocaleString()}` : ''}.
          </p>
          <Button
            type="button"
            size="lg"
            className="w-full"
            disabled={busy !== null}
            onClick={() => void act('apply', `${path}/apply`)}
          >
            {busy === 'apply' ? 'Starting…' : `Deploy to ${deployment.environment.name}`}
          </Button>
        </>
      ) : (
        <>
          <label className="flex items-start gap-2 text-sm">
            <input
              type="checkbox"
              className="mt-1"
              checked={reviewed}
              onChange={(event) => setReviewed(event.target.checked)}
            />
            I looked at the changes, the price and the rules.
          </label>
          <div className="flex flex-wrap gap-2">
            <Button
              type="button"
              disabled={!reviewed || busy !== null}
              onClick={() =>
                void act('approve', `${path}/approve`, { decision: 'APPROVED', plan_hash: deployment.plan_hash })
              }
            >
              {busy === 'approve' ? 'Approving…' : 'Approve'}
            </Button>
            <Button
              type="button"
              variant="outline"
              disabled={busy !== null}
              onClick={() =>
                void act('reject', `${path}/approve`, {
                  decision: 'REJECTED',
                  plan_hash: deployment.plan_hash,
                  reason: 'Rejected in review'
                })
              }
            >
              Reject
            </Button>
          </div>
        </>
      )}
      <details className="text-xs text-muted-foreground">
        <summary className="cursor-pointer">Fingerprint of the plan</summary>
        <code className="mt-1 block break-all font-mono">{deployment.plan_hash}</code>
      </details>
    </Panel>
  )
}

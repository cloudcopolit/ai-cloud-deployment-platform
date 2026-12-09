'use client'

import Link from 'next/link'
import { useRouter } from 'next/navigation'
import { useState } from 'react'
import { ArrowRight } from 'lucide-react'

import { AgentAvatar } from '@/components/agents/agent-avatar'
import { CapabilityBadge, ErrorState } from '@/components/app/states'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { AGENTS } from '@/lib/agents'
import { apiFetch } from '@/lib/api/client'
import type { ApiFailure } from '@/lib/api/result'
import { ArchitectureVersionSchema } from '@/lib/api/schemas'

/** After analysis: collect WorkloadProfile and hand the report to the Architect agent. */
export function ArchitectHandoff({
  analysisId,
  projectId,
  existingHref,
  allowBlocked = false
}: {
  analysisId: string
  projectId: string
  existingHref: string | null
  allowBlocked?: boolean
}) {
  const router = useRouter()
  const [busy, setBusy] = useState(false)
  const [failure, setFailure] = useState<ApiFailure | null>(null)
  const [expectedUsers, setExpectedUsers] = useState('10000')
  const [peakRatio, setPeakRatio] = useState('3')
  const [region, setRegion] = useState('us-east-1')
  const [availability, setAvailability] = useState('99.9')
  const [growthGb, setGrowthGb] = useState('20')

  async function propose() {
    setBusy(true)
    setFailure(null)
    const users = Math.max(1, Number.parseInt(expectedUsers, 10) || 1000)
    const ratio = Math.max(1, Number.parseFloat(peakRatio) || 3)
    const sla = Math.min(99.999, Math.max(90, Number.parseFloat(availability) || 99.9))
    const growth = Math.max(0, Number.parseFloat(growthGb) || 5)

    const res = await apiFetch(`/analyses/${analysisId}/architectures`, ArchitectureVersionSchema, {
      method: 'POST',
      body: {
        region,
        allow_blocked: allowBlocked,
        workload_profile: {
          expected_users: users,
          peak_to_avg_ratio: ratio,
          region,
          monthly_data_growth_gb: growth,
          availability_target: sla,
          avg_requests_per_user_per_day: 10
        }
      }
    })
    if (!res.ok) {
      setBusy(false)
      return setFailure(res)
    }
    router.push(
      `/projects/${projectId}/architectures/${res.data.architecture_id}/versions/${res.data.version_number}?build=1`
    )
  }

  return (
    <section
      aria-labelledby="handoff"
      className="relative overflow-hidden rounded-2xl border border-primary/40 bg-card p-5 space-y-4"
    >
      <div aria-hidden className="bg-brand-gradient absolute inset-x-0 top-0 h-1" />
      <div className="flex flex-wrap items-center gap-4">
        <AgentAvatar agent={AGENTS.ARCHITECTURE} size="lg" working={busy} />
        <div className="min-w-0 flex-1 space-y-1">
          <h2 id="handoff" className="flex flex-wrap items-center gap-2 font-display text-lg font-semibold">
            {allowBlocked ? 'Preview Architecture Anyway (Blockers Present)' : 'Next: the Architect agent'}
            <CapabilityBadge level="REAL" />
          </h2>
          <p className="text-sm text-muted-foreground">
            Set your workload profile to drive AWS Price List sizing, serverless vs. container selection, and
            Well-Architected Policy-RAG citations. Nothing is created in AWS.
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          {existingHref ? (
            <Button variant="outline" asChild>
              <Link href={existingHref}>Open latest proposal</Link>
            </Button>
          ) : null}
          <Button type="button" onClick={propose} disabled={busy}>
            {busy ? 'Designing…' : 'Propose architecture'}
            <ArrowRight className="ml-1.5 size-4" aria-hidden />
          </Button>
        </div>
      </div>

      <div className="grid gap-3 rounded-xl border bg-muted/30 p-3 sm:grid-cols-5">
        <div className="space-y-1">
          <Label htmlFor="wp-users" className="text-xs">Expected users</Label>
          <Input
            id="wp-users"
            type="number"
            min={1}
            value={expectedUsers}
            onChange={(e) => setExpectedUsers(e.target.value)}
            disabled={busy}
          />
        </div>
        <div className="space-y-1">
          <Label htmlFor="wp-peak" className="text-xs">Peak/avg ratio</Label>
          <Input
            id="wp-peak"
            type="number"
            min={1}
            step="0.5"
            value={peakRatio}
            onChange={(e) => setPeakRatio(e.target.value)}
            disabled={busy}
          />
        </div>
        <div className="space-y-1">
          <Label htmlFor="wp-region" className="text-xs">AWS region</Label>
          <select
            id="wp-region"
            value={region}
            onChange={(e) => setRegion(e.target.value)}
            disabled={busy}
            className="flex h-9 w-full rounded-md border border-input bg-background px-2.5 text-sm"
          >
            <option value="us-east-1">us-east-1</option>
            <option value="eu-west-1">eu-west-1</option>
            <option value="ap-southeast-1">ap-southeast-1 (fallback)</option>
          </select>
        </div>
        <div className="space-y-1">
          <Label htmlFor="wp-sla" className="text-xs">Availability (%)</Label>
          <select
            id="wp-sla"
            value={availability}
            onChange={(e) => setAvailability(e.target.value)}
            disabled={busy}
            className="flex h-9 w-full rounded-md border border-input bg-background px-2.5 text-sm"
          >
            <option value="99.9">99.9% (Standard)</option>
            <option value="99.99">99.99% (Multi-AZ)</option>
          </select>
        </div>
        <div className="space-y-1">
          <Label htmlFor="wp-growth" className="text-xs">Data growth (GB/mo)</Label>
          <Input
            id="wp-growth"
            type="number"
            min={0}
            value={growthGb}
            onChange={(e) => setGrowthGb(e.target.value)}
            disabled={busy}
          />
        </div>
      </div>

      {failure ? <ErrorState failure={failure} /> : null}
    </section>
  )
}

'use client'

import { useEffect, useState } from 'react'
import { useRouter } from 'next/navigation'
import { CheckCircle2, FileCode2, GripVertical, MessageSquare, Plus, Terminal, Trash2 } from 'lucide-react'

import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { apiFetch } from '@/lib/api/client'
import {
  ArchitectureEditResponseSchema,
  ArchitectureTemplateSchema,
  type ArchitecturePlan,
  type ArchitectureTemplate
} from '@/lib/api/schemas'

const PALETTE_RESOURCES = [
  { id: 'alb', type: 'alb', label: 'Application Load Balancer', config: { scheme: 'internet-facing' } },
  { id: 'cache-redis', type: 'elasticache', label: 'ElastiCache Redis', config: { engine: 'redis', node_type: 'cache.t4g.micro' } },
  { id: 'queue', type: 'sqs', label: 'SQS Queue', config: { visibility_timeout_sec: 30 } },
  { id: 'ec2-worker', type: 'other', label: 'EC2 Instance', config: { instance_type: 't4g.micro' } },
  { id: 'assets-s3', type: 's3', label: 'S3 Bucket', config: { versioning: true } }
] as const

export function InteractiveArchitectureWorkspace({
  projectId,
  architectureId,
  versionNumber,
  plan
}: {
  projectId: string
  architectureId: string
  versionNumber: number
  plan: ArchitecturePlan
}) {
  const router = useRouter()
  const [chatInput, setChatInput] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [diffSummary, setDiffSummary] = useState<string[]>([])
  const [conflicts, setConflicts] = useState<string[]>([])
  const [format, setFormat] = useState<'cloudformation' | 'sam' | 'terraform' | 'ansible'>('cloudformation')
  const [networkMode, setNetworkMode] = useState<'managed' | 'external'>('managed')
  const [template, setTemplate] = useState<ArchitectureTemplate | null>(null)

  useEffect(() => {
    let active = true
    apiFetch(
      `/architectures/${architectureId}/versions/${versionNumber}/template?format=${format}&network_mode=${networkMode}`,
      ArchitectureTemplateSchema
    ).then((res) => {
      if (active && res.ok) setTemplate(res.data)
    })
    return () => {
      active = false
    }
  }, [architectureId, versionNumber, format, networkMode])

  async function applyTurn(payload: { chat_message?: string; canvas_events?: Record<string, unknown>[] }) {
    setBusy(true)
    setError(null)
    const res = await apiFetch(
      `/architectures/${architectureId}/versions/${versionNumber}/edit`,
      ArchitectureEditResponseSchema,
      {
        method: 'POST',
        body: { ...payload, format, use_sam: format === 'sam', network_mode: networkMode }
      }
    )
    setBusy(false)
    if (!res.ok) {
      setError(res.message)
      return
    }
    setDiffSummary(res.data.diff_summary)
    setConflicts(res.data.conflicts)
    setTemplate({
      format: res.data.validation.format,
      stack_name: 'cloudpilot-app',
      region: plan.region,
      network_mode: networkMode,
      template_yaml: res.data.template_yaml,
      validation: res.data.validation,
      deploy_commands: res.data.deploy_commands
    })
    if (res.data.version.version_number !== versionNumber) {
      router.push(
        `/projects/${projectId}/architectures/${architectureId}/versions/${res.data.version.version_number}`
      )
    }
  }

  function handleDrop(e: React.DragEvent<HTMLDivElement>) {
    e.preventDefault()
    const raw = e.dataTransfer.getData('application/cloudpilot-resource')
    if (!raw) return
    const item = JSON.parse(raw) as (typeof PALETTE_RESOURCES)[number]
    const suffix = plan.components.some((c) => c.id === item.id) ? `-${plan.components.length + 1}` : ''
    void applyTurn({
      canvas_events: [
        {
          event_type: 'resource_added',
          resource_id: `${item.id}${suffix}`,
          resource_type: item.type,
          config: item.config,
          timestamp_seq: Date.now()
        }
      ]
    })
  }

  return (
    <div className="space-y-6">
      <section className="grid gap-6 lg:grid-cols-2">
        {/* Phase 3: Chat + Drag-and-Drop Canvas Palette */}
        <div className="space-y-4 rounded-2xl border p-4 sm:p-5">
          <div className="flex items-center justify-between">
            <h3 className="flex items-center gap-2 font-semibold">
              <MessageSquare className="size-4" aria-hidden />
              Chat &amp; Drag-and-Drop Editor (Phase 3)
            </h3>
            <Badge variant="outline">v{versionNumber}</Badge>
          </div>

          <form
            className="flex gap-2"
            onSubmit={(e) => {
              e.preventDefault()
              if (!chatInput.trim() || busy) return
              const msg = chatInput.trim()
              setChatInput('')
              void applyTurn({ chat_message: msg })
            }}
          >
            <Input
              value={chatInput}
              onChange={(e) => setChatInput(e.target.value)}
              placeholder='e.g. "switch the DB to Aurora" or "add an ALB"'
              disabled={busy}
            />
            <Button type="submit" disabled={busy || !chatInput.trim()}>
              {busy ? 'Applying…' : 'Apply'}
            </Button>
          </form>

          <div className="space-y-2">
            <p className="text-xs font-medium text-muted-foreground">
              Drag a resource onto the canvas or click + to add:
            </p>
            <div className="flex flex-wrap gap-2">
              {PALETTE_RESOURCES.map((item) => (
                <button
                  key={item.id}
                  type="button"
                  draggable
                  onDragStart={(e) =>
                    e.dataTransfer.setData('application/cloudpilot-resource', JSON.stringify(item))
                  }
                  onClick={() => {
                    const suffix = plan.components.some((c) => c.id === item.id)
                      ? `-${plan.components.length + 1}`
                      : ''
                    void applyTurn({
                      canvas_events: [
                        {
                          event_type: 'resource_added',
                          resource_id: `${item.id}${suffix}`,
                          resource_type: item.type,
                          config: item.config,
                          timestamp_seq: Date.now()
                        }
                      ]
                    })
                  }}
                  disabled={busy}
                  className="inline-flex items-center gap-1.5 rounded-lg border bg-muted/40 px-2.5 py-1.5 text-xs hover:bg-muted"
                >
                  <GripVertical className="size-3 text-muted-foreground" aria-hidden />
                  <Plus className="size-3" aria-hidden />
                  {item.label}
                </button>
              ))}
            </div>
          </div>

          <div
            onDragOver={(e) => e.preventDefault()}
            onDrop={handleDrop}
            className="rounded-xl border border-dashed p-3 text-xs text-muted-foreground"
          >
            <p className="mb-2 font-medium text-foreground">Active Components (Drop zone)</p>
            <div className="flex flex-wrap gap-1.5">
              {plan.components.map((c) => (
                <span
                  key={c.id}
                  className="inline-flex items-center gap-1 rounded-md border bg-background px-2 py-1 font-mono text-[11px] text-foreground"
                >
                  {c.id} ({c.type})
                  {c.type !== 'vpc' ? (
                    <button
                      type="button"
                      aria-label={`Remove ${c.id}`}
                      disabled={busy}
                      onClick={() =>
                        void applyTurn({
                          canvas_events: [
                            {
                              event_type: 'resource_removed',
                              resource_id: c.id,
                              timestamp_seq: Date.now()
                            }
                          ]
                        })
                      }
                      className="ml-1 text-muted-foreground hover:text-destructive"
                    >
                      <Trash2 className="size-3" />
                    </button>
                  ) : null}
                </span>
              ))}
            </div>
          </div>

          {error ? <p className="text-xs text-destructive">{error}</p> : null}
          {diffSummary.length > 0 ? (
            <ul className="space-y-1 rounded-lg bg-muted/50 p-2.5 font-mono text-xs">
              {diffSummary.map((line) => (
                <li key={line}>{line}</li>
              ))}
            </ul>
          ) : null}
          {conflicts.length > 0 ? (
            <ul className="space-y-1 rounded-lg border border-amber-500/40 bg-amber-500/10 p-2.5 text-xs">
              {conflicts.map((c) => (
                <li key={c}>{c}</li>
              ))}
            </ul>
          ) : null}
        </div>

        {/* Phase 4: CloudFormation / SAM YAML & Deploy Commands */}
        <div className="space-y-4 rounded-2xl border p-4 sm:p-5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="flex items-center gap-2 font-semibold">
              <FileCode2 className="size-4" aria-hidden />
              IaC Template: CloudFormation / SAM / Terraform (Phase 4)
            </h3>
            <div className="flex items-center gap-2">
              <Button
                type="button"
                size="sm"
                variant={format === 'cloudformation' ? 'default' : 'outline'}
                onClick={() => setFormat('cloudformation')}
              >
                CFN
              </Button>
              <Button
                type="button"
                size="sm"
                variant={format === 'sam' ? 'default' : 'outline'}
                onClick={() => setFormat('sam')}
              >
                SAM
              </Button>
              <Button
                type="button"
                size="sm"
                variant={format === 'terraform' ? 'default' : 'outline'}
                onClick={() => setFormat('terraform')}
              >
                Terraform
              </Button>
              <Button
                type="button"
                size="sm"
                variant={format === 'ansible' ? 'default' : 'outline'}
                onClick={() => setFormat('ansible')}
              >
                Ansible
              </Button>
              <Button
                type="button"
                size="sm"
                variant="outline"
                onClick={() => setNetworkMode((m) => (m === 'managed' ? 'external' : 'managed'))}
              >
                VPC: {networkMode}
              </Button>
            </div>
          </div>

          {template ? (
            <>
              <div className="flex flex-wrap items-center gap-2 text-xs">
                <Badge variant={template.validation.valid ? 'default' : 'destructive'}>
                  <CheckCircle2 className="mr-1 size-3" aria-hidden />
                  {template.validation.valid ? 'Valid' : 'Invalid'} ({template.validation.validator})
                </Badge>
                <span className="text-muted-foreground">Region: {template.region}</span>
              </div>

              <pre
                tabIndex={0}
                aria-label="Generated infrastructure template"
                className="max-h-72 overflow-auto rounded-xl border bg-muted/40 p-3 font-mono text-[11px] leading-relaxed"
              >
                {template.template_yaml}
              </pre>

              <div className="space-y-1.5">
                <p className="flex items-center gap-1.5 text-xs font-medium text-muted-foreground">
                  <Terminal className="size-3.5" aria-hidden />
                  Deploy commands (non-executing)
                </p>
                {template.deploy_commands.map((cmd) => (
                  <pre
                    key={cmd}
                    tabIndex={0}
                    className="overflow-x-auto rounded-lg border bg-background px-2.5 py-1.5 font-mono text-[11px]"
                  >
                    {cmd}
                  </pre>
                ))}
                <div className="rounded-lg border bg-muted/30 p-2.5 text-[11px] text-muted-foreground">
                  <p className="font-medium text-foreground">CI/CD vs. Web UI rollback</p>
                  <p className="mt-0.5">
                    Generated GitHub Actions automated rollback requires{' '}
                    <code className="font-mono">PREVIOUS_STAGING_IMAGE_DIGEST</code>,{' '}
                    <code className="font-mono">PREVIOUS_PRODUCTION_IMAGE_DIGEST</code>,{' '}
                    <code className="font-mono">STAGING_HEALTH_URL</code>, and{' '}
                    <code className="font-mono">PRODUCTION_HEALTH_URL</code>. Web UI rollback creates an
                    approval-gated deployment plan instead of mutating AWS automatically.
                  </p>
                </div>
              </div>
            </>
          ) : (
            <p className="text-sm text-muted-foreground">Loading CloudFormation template…</p>
          )}
        </div>
      </section>
    </div>
  )
}

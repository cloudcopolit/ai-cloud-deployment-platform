'use client'

import { useRouter } from 'next/navigation'
import { useState } from 'react'
import { Plus, X } from 'lucide-react'

import { Field } from '@/components/app/field'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { apiFetch } from '@/lib/api/client'
import { ArchitectureEditResponseSchema, type ArchitecturePlan } from '@/lib/api/schemas'
import { describe } from './catalog'

/** Only what CloudPilot can deploy (ai/src/cloudpilot_ai/automation.py); others can be asked for in words. */
const PALETTE = [
  { type: 'rds', id: 'database', label: 'PostgreSQL database', config: { engine: 'postgres' } },
  { type: 'elasticache', id: 'cache', label: 'Cache', config: { engine: 'redis', node_type: 'cache.t4g.micro' } }
] as const

type Turn = { chat_message?: string; canvas_events?: Record<string, unknown>[] }

/** Each change makes a new version; this one stays as it is. */
export function DesignEditor({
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
  const [words, setWords] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string>()
  const [said, setSaid] = useState<string[]>([])

  async function change(turn: Turn) {
    setBusy(true)
    setError(undefined)
    setSaid([])
    const result = await apiFetch(
      `/architectures/${architectureId}/versions/${versionNumber}/edit`,
      ArchitectureEditResponseSchema,
      {
        method: 'POST',
        body: turn
      }
    )
    setBusy(false)
    if (!result.ok) return setError(result.message)
    setWords('')
    const made = result.data.version.version_number
    if (made !== versionNumber) return router.push(`/projects/${projectId}/architectures/${architectureId}/versions/${made}`)
    setSaid([...result.data.diff_summary, ...result.data.conflicts])
  }
  const event = (event_type: string, resource_id: string, more = {}) =>
    void change({ canvas_events: [{ event_type, resource_id, ...more }] })

  const missing = PALETTE.filter((item) => !plan.components.some((part) => part.type === item.type))
  return (
    <div className="space-y-5 rounded-xl border p-4 sm:p-5">
      <form
        className="flex flex-wrap items-start gap-2"
        onSubmit={(submitted) => {
          submitted.preventDefault()
          if (words.trim() && !busy) void change({ chat_message: words.trim() })
        }}
      >
        <Field
          label="What should be different?"
          hint="A new version is made. This one stays."
          error={error}
          className="min-w-64 flex-1"
        >
          {(control) => (
            <Input
              {...control}
              value={words}
              maxLength={500}
              disabled={busy}
              placeholder="Two copies of the web service"
              onChange={(typed) => setWords(typed.target.value)}
            />
          )}
        </Field>
        <Button type="submit" className="mt-6.5" disabled={busy || !words.trim()}>
          {busy ? 'Changing…' : 'Change it'}
        </Button>
      </form>
      {said.length ? (
        <ul role="status" className="list-disc space-y-1 ps-5 text-sm">
          {said.map((line) => (
            <li key={line}>{line}</li>
          ))}
        </ul>
      ) : null}
      <div className="space-y-2">
        <h3 className="text-sm font-medium">Parts</h3>
        <ul className="flex flex-wrap gap-2">
          {plan.components.map((part) => (
            <li key={part.id} className="inline-flex min-h-8 items-center gap-1 rounded-lg border ps-2.5 text-sm">
              {describe(part).label}
              <span className="font-mono text-xs text-muted-foreground">{part.id}</span>
              {part.type === 'vpc' ? (
                <span className="w-2.5" />
              ) : (
                <Button
                  type="button"
                  variant="ghost"
                  size="icon-sm"
                  aria-label={`Leave out ${part.id}`}
                  title={`Leave out ${part.id}`}
                  disabled={busy}
                  onClick={() => event('resource_removed', part.id)}
                >
                  <X aria-hidden />
                </Button>
              )}
            </li>
          ))}
          {missing.map((item) => (
            <li key={item.id}>
              <Button
                type="button"
                variant="outline"
                size="sm"
                disabled={busy}
                onClick={() => event('resource_added', item.id, { resource_type: item.type, config: item.config })}
              >
                <Plus aria-hidden /> Add: {item.label}
              </Button>
            </li>
          ))}
        </ul>
      </div>
    </div>
  )
}

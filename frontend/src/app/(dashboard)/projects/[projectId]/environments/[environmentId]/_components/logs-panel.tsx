'use client'

import { useCallback, useEffect, useRef, useState } from 'react'
import { Copy, RefreshCw, Search } from 'lucide-react'
import { toast } from 'sonner'

import { CheckboxField, Field } from '@/components/app/field'
import { EmptyState, ErrorState } from '@/components/app/states'
import { LogLines } from '@/components/observe/log-lines'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Select } from '@/components/ui/select'
import { Skeleton } from '@/components/ui/skeleton'
import { inBackground } from '@/lib/api/client'
import type { ApiFailure } from '@/lib/api/result'
import type { Environment, Logs } from '@/lib/api/schemas'
import { SPANS, asText, withEarlier } from '@/lib/observe/logs'
import { look } from '@/lib/observe/read'

const FOLLOW_MS = 5000
type Filter = { service: string; minutes: number; search: string; healthChecks: boolean }

export function LogsPanel({ environment }: { environment: Environment }) {
  const [filter, setFilter] = useState<Filter>({ service: '', minutes: 60, search: '', healthChecks: false })
  const [words, setWords] = useState('')
  const [logs, setLogs] = useState<Logs | null>(null)
  const [failure, setFailure] = useState<ApiFailure | null>(null)
  const [missing, setMissing] = useState<string | null>(null)
  const [busy, setBusy] = useState(true)
  const [follow, setFollow] = useState(false)
  const [seen, setSeen] = useState<string[]>(() => Object.keys(environment.settings.services))
  const [wrap, setWrap] = useState(true)
  const search = useRef<HTMLInputElement>(null)

  const load = useCallback(
    async (signal: AbortSignal, before?: string) => {
      const ask = {
        ...(filter.service ? { service: filter.service } : {}),
        ...(filter.search ? { search: filter.search } : {}),
        ...(before ? { until: before } : {}),
        health_checks: filter.healthChecks,
        since: new Date(Date.now() - filter.minutes * 60_000).toISOString()
      }
      try {
        const result = await look(environment.id, 'logs', ask, signal)
        setBusy(false)
        setFailure(result.ok ? null : result)
        const found = result.ok ? result.data.logs : null
        if (!found) return
        setMissing(result.ok ? result.data.message : null)
        setLogs((shown) => (before && shown ? { lines: withEarlier(found.lines, shown.lines), more: found.more } : found))
        setSeen((known) => [...new Set([...known, ...found.lines.map((line) => line.service)])].sort())
      } catch {
        // the filter changed before the answer came
      }
    },
    [environment.id, filter]
  )
  useEffect(() => {
    const controller = new AbortController()
    let timer: ReturnType<typeof setTimeout> | undefined
    const run = async () => {
      if (!document.hidden) await load(controller.signal)
      inBackground(controller.signal) // from now on the page asks by itself
      if (follow && !controller.signal.aborted) timer = setTimeout(() => void run(), FOLLOW_MS)
    }
    void run()
    return () => {
      clearTimeout(timer)
      controller.abort()
    }
  }, [load, follow])

  function change(part: Partial<Filter>) {
    setBusy(true)
    setFilter((now) => ({ ...now, ...part }))
  }
  const lines = logs?.lines ?? []

  return (
    <div className="space-y-4">
      <form
        className="flex flex-wrap items-end gap-3"
        onSubmit={(event) => {
          event.preventDefault()
          change({ search: words.trim() })
        }}
      >
        <div className="w-full sm:w-44">
          <Field label="Time">
            {(control) => (
              <Select {...control} value={filter.minutes} onChange={(event) => change({ minutes: Number(event.target.value) })}>
                {SPANS.map((span) => (
                  <option key={span.minutes} value={span.minutes}>
                    {span.label}
                  </option>
                ))}
              </Select>
            )}
          </Field>
        </div>
        <div className="w-full sm:w-44">
          <Field label="Service">
            {(control) => (
              <Select {...control} value={filter.service} onChange={(event) => change({ service: event.target.value })}>
                <option value="">All of them</option>
                {seen.map((name) => (
                  <option key={name} value={name}>
                    {name}
                  </option>
                ))}
              </Select>
            )}
          </Field>
        </div>
        <div className="min-w-48 flex-1">
          <Field label="Lines that contain">
            {(control) => (
              <Input
                {...control}
                ref={search}
                type="search"
                value={words}
                maxLength={200}
                autoComplete="off"
                onChange={(event) => setWords(event.target.value)}
              />
            )}
          </Field>
        </div>
        <Button type="submit" variant="outline">
          {words.trim() === filter.search ? <RefreshCw aria-hidden /> : <Search aria-hidden />}
          {words.trim() === filter.search ? 'Refresh' : 'Search'}
        </Button>
      </form>
      <div className="flex flex-wrap items-center justify-between gap-3 text-sm">
        <div className="flex flex-wrap gap-x-6 gap-y-2">
          <CheckboxField
            checked={follow}
            onChange={(event) => {
              setFollow(event.target.checked)
            }}
          >
            Follow new lines
          </CheckboxField>
          <CheckboxField checked={wrap} onChange={(event) => setWrap(event.target.checked)}>
            Wrap long lines
          </CheckboxField>
          {environment.server_id ? null : (
            <CheckboxField checked={filter.healthChecks} onChange={(event) => change({ healthChecks: event.target.checked })}>
              Show health checks
            </CheckboxField>
          )}
        </div>
        <span className="flex items-center gap-3 text-muted-foreground">
          <span role="status">
            {busy ? (environment.server_id ? 'Asking the server…' : 'Reading…') : `${lines.length} lines`}
          </span>
          <Button
            type="button"
            variant="ghost"
            size="sm"
            disabled={!lines.length}
            onClick={() => void navigator.clipboard.writeText(asText(lines)).then(() => toast.success('Lines copied'))}
          >
            <Copy aria-hidden /> Copy
          </Button>
        </span>
      </div>
      {failure ? <ErrorState failure={failure} /> : null}
      {missing ? <p className="text-sm text-muted-foreground">{missing}</p> : null}
      {!logs && !failure ? <Skeleton className="h-96 w-full rounded-xl" /> : null}
      {logs && !lines.length ? (
        <EmptyState title={filter.search ? 'No line contains this' : 'Nothing was written in this time'}>
          CloudPilot shows what the application writes to its standard output. It keeps no copy.
        </EmptyState>
      ) : null}
      {lines.length ? (
        <LogLines
          // another question begins at the end of its answer
          key={JSON.stringify(filter)}
          lines={lines}
          label="Log lines"
          wrap={wrap}
          busy={busy && !follow}
          onSearch={() => search.current?.focus()}
          className="h-[60vh] min-h-72"
          before={
            logs?.more ? (
              <div className="px-4 py-2 font-primary">
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  disabled={busy}
                  onClick={() => {
                    setFollow(false)
                    setBusy(true)
                    void load(new AbortController().signal, lines[0]?.at)
                  }}
                >
                  Earlier lines
                </Button>
              </div>
            ) : null
          }
        />
      ) : null}
    </div>
  )
}

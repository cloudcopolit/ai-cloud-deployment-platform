'use client'

import { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react'
import { Copy, RefreshCw, Search } from 'lucide-react'
import { toast } from 'sonner'

import { CheckboxField, Field } from '@/components/app/field'
import { EmptyState, ErrorState } from '@/components/app/states'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Select } from '@/components/ui/select'
import { Skeleton } from '@/components/ui/skeleton'
import { inBackground } from '@/lib/api/client'
import type { ApiFailure } from '@/lib/api/result'
import type { Environment, Logs } from '@/lib/api/schemas'
import { SPANS, asText, lineTime, looksLikeTrouble, withEarlier } from '@/lib/observe/logs'
import { look } from '@/lib/observe/read'
import { cn } from '@/lib/utils'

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
  const box = useRef<HTMLDivElement>(null)
  const atEnd = useRef(true)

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
  // new lines come at the end; whoever scrolled up to read is left alone
  useLayoutEffect(() => {
    if (box.current && atEnd.current) box.current.scrollTop = box.current.scrollHeight
  }, [logs])

  function change(part: Partial<Filter>) {
    atEnd.current = true
    setBusy(true)
    setFilter((now) => ({ ...now, ...part }))
  }
  const lines = logs?.lines ?? []
  const several = new Set(lines.map((line) => line.service)).size > 1
  const now = new Date()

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
              atEnd.current = true
              setFollow(event.target.checked)
            }}
          >
            Follow new lines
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
        <div
          ref={box}
          role="region"
          aria-label="Log lines"
          aria-busy={busy}
          tabIndex={0}
          className={cn(
            'h-[60vh] min-h-72 overflow-auto rounded-xl border bg-card py-2 font-mono text-xs leading-5 outline-none transition-opacity focus-visible:ring-3 focus-visible:ring-ring/50',
            busy && !follow && 'opacity-60'
          )}
          onScroll={(event) => {
            const { scrollHeight, scrollTop, clientHeight } = event.currentTarget
            atEnd.current = scrollHeight - scrollTop - clientHeight < 24
          }}
        >
          {logs?.more ? (
            <div className="px-4 py-2 font-primary">
              <Button
                type="button"
                variant="outline"
                size="sm"
                disabled={busy}
                onClick={() => {
                  atEnd.current = false
                  setFollow(false)
                  setBusy(true)
                  void load(new AbortController().signal, lines[0]?.at)
                }}
              >
                Earlier lines
              </Button>
            </div>
          ) : null}
          <ol>
            {lines.map((line, i) => (
              <li
                key={`${line.at}/${line.copy_id}/${i}`}
                className={cn(
                  'flex flex-wrap gap-x-3 border-s-2 border-transparent px-4 hover:bg-muted',
                  looksLikeTrouble(line.text) && 'border-destructive bg-destructive/5'
                )}
              >
                <time dateTime={line.at} title={line.at} className="shrink-0 text-muted-foreground tabular-nums">
                  {lineTime(line.at, now)}
                </time>
                {several ? <span className="w-20 shrink-0 truncate text-muted-foreground">{line.service}</span> : null}
                <span className="min-w-0 flex-1 wrap-anywhere whitespace-pre-wrap max-sm:basis-full">{line.text}</span>
              </li>
            ))}
          </ol>
        </div>
      ) : null}
    </div>
  )
}

'use client'

import { useState } from 'react'

import { CopyButton } from '@/components/app/copy-button'
import { SearchField } from '@/components/app/search-field'
import { Time, Zone } from '@/components/app/time'
import { Select } from '@/components/ui/select'
import type { LogLine } from '@/lib/api/schemas'
import { asText, looksLikeTrouble } from '@/lib/observe/logs'
import { cn } from '@/lib/utils'

/** The fields of a line that is JSON, or null for plain text. */
function fields(text: string): [string, string][] | null {
  if (!text.startsWith('{')) return null
  try {
    return Object.entries(JSON.parse(text) as Record<string, unknown>).map(([name, value]) => [
      name,
      typeof value === 'string' ? value : JSON.stringify(value)
    ])
  } catch {
    return null
  }
}

function Line({ line, wrap }: { line: LogLine; wrap: boolean }) {
  const parts = fields(line.text)
  const trouble = looksLikeTrouble(line.text)
  const message = parts?.find(([name]) => name === 'message' || name === 'msg')?.[1] ?? line.text
  const text = (
    <>
      {trouble && !/^\W*(error|fatal|panic)\b/i.test(message) ? (
        <span className="me-2 font-semibold text-destructive">Error</span>
      ) : null}
      {message}
    </>
  )
  return (
    <li
      className={cn(
        'grid grid-cols-[5.5rem_5rem_minmax(0,1fr)] gap-x-2 border-s-2 border-transparent px-3 max-sm:grid-cols-[5.5rem_minmax(0,1fr)]',
        trouble && 'border-destructive bg-destructive/5'
      )}
    >
      <Time at={line.at} show="clock" className="text-muted-foreground" />
      <span className="truncate text-muted-foreground">{line.service}</span>
      {parts ? (
        <details className="min-w-0 max-sm:col-span-2">
          <summary className={cn('cursor-pointer', wrap ? 'break-words' : 'truncate')}>{text}</summary>
          <dl className="my-1 grid grid-cols-[max-content_minmax(0,1fr)] gap-x-4 rounded-md border bg-background px-3 py-1.5">
            {parts.map(([name, value]) => (
              <div key={name} className="contents">
                <dt className="text-muted-foreground">{name}</dt>
                <dd className="break-words">{value}</dd>
              </div>
            ))}
          </dl>
        </details>
      ) : (
        <span className={cn('min-w-0 max-sm:col-span-2', wrap ? 'break-words whitespace-pre-wrap' : 'truncate')}>{text}</span>
      )}
    </li>
  )
}

/** Log lines that are already here. "Filter" only narrows them; it never asks for others. */
export function LogView({ lines, title, tools = true }: { lines: LogLine[]; title: string; tools?: boolean }) {
  const [filter, setFilter] = useState('')
  const [service, setService] = useState('')
  const [level, setLevel] = useState('')
  const [wrap, setWrap] = useState(true)
  const services = [...new Set(lines.map((line) => line.service))]
  const shown = lines.filter(
    (line) =>
      (!service || line.service === service) &&
      (!level || looksLikeTrouble(line.text)) &&
      line.text.toLowerCase().includes(filter.trim().toLowerCase())
  )
  const narrowed = shown.length !== lines.length
  return (
    <div className="space-y-2.5">
      {tools ? (
        <div className="flex flex-wrap items-center gap-2">
          <SearchField
            kind="filter"
            noun="these lines"
            value={filter}
            onChange={setFilter}
            status={narrowed ? `${shown.length} of ${lines.length}` : `${lines.length} lines`}
          />
          <Select aria-label="Service" value={service} onChange={(event) => setService(event.target.value)} className="w-auto">
            <option value="">All services</option>
            {services.map((name) => (
              <option key={name}>{name}</option>
            ))}
          </Select>
          <Select aria-label="Severity" value={level} onChange={(event) => setLevel(event.target.value)} className="w-auto">
            <option value="">All lines</option>
            <option value="error">Only errors</option>
          </Select>
          <label className="flex min-h-9 items-center gap-2 text-sm">
            <input
              type="checkbox"
              className="size-4 accent-info"
              checked={wrap}
              onChange={(event) => setWrap(event.target.checked)}
            />
            Wrap
          </label>
          <span className="ms-auto">
            <CopyButton text={asText(shown)} what="these lines" />
          </span>
        </div>
      ) : null}
      <div className="overflow-hidden rounded-xl border">
        <p className="flex justify-between border-b bg-muted px-3 py-1.5 text-xs text-muted-foreground">
          <span>{title}</span>
          <span>
            Times in <Zone at={lines[0]?.at ?? ''} />
          </span>
        </p>
        {shown.length ? (
          <ul
            tabIndex={0}
            dir="ltr"
            aria-label={title}
            className="max-h-96 overflow-y-auto py-1.5 font-mono text-[0.8125rem] leading-6"
          >
            {shown.map((line, i) => (
              <Line key={i} line={line} wrap={wrap} />
            ))}
          </ul>
        ) : (
          <p className="p-6 text-center text-sm text-muted-foreground">No line matches these filters.</p>
        )}
      </div>
    </div>
  )
}

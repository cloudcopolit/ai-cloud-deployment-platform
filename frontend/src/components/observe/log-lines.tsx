'use client'

import dynamic from 'next/dynamic'
import { useLayoutEffect, useRef, useState } from 'react'

import type { LogLine } from '@/lib/api/schemas'
import { looksLikeTrouble, lineTime } from '@/lib/observe/logs'
import { cn } from '@/lib/utils'

/** From here on only the lines on the screen are drawn. */
export const MANY = 500

const Window = dynamic(() => import('./log-window').then((file) => file.LogWindow), { ssr: false })

/** The fields of a line that is JSON, or null for plain text. */
function fieldsOf(text: string): [string, string][] | null {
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

export function Line({ line, several, now, wrap }: { line: LogLine; several: boolean; now: Date; wrap: boolean }) {
  const fields = fieldsOf(line.text)
  const trouble = looksLikeTrouble(line.text)
  const message = fields?.find(([name]) => name === 'message' || name === 'msg')?.[1] ?? line.text
  const text = (
    <>
      {/* the red edge says it to those who see it; a line that does not say it itself gets the word */}
      {trouble && !/^\W*(error|fatal|panic)\b/i.test(message) ? (
        <span className="me-2 font-semibold text-destructive">Error</span>
      ) : null}
      {message}
    </>
  )
  const look = wrap ? 'wrap-anywhere whitespace-pre-wrap' : 'truncate'
  return (
    <div
      className={cn(
        'flex flex-wrap gap-x-3 border-s-2 border-transparent px-4 hover:bg-muted sm:flex-nowrap',
        trouble && 'border-destructive bg-destructive/5'
      )}
    >
      <time dateTime={line.at} title={line.at} className="shrink-0 text-muted-foreground tabular-nums">
        {lineTime(line.at, now)}
      </time>
      {several ? (
        <span className="w-20 shrink-0 truncate text-muted-foreground" title={line.service}>
          {line.service}
        </span>
      ) : null}
      {fields ? (
        <details className="min-w-0 flex-1 max-sm:basis-full">
          <summary className={cn('cursor-pointer', look)}>{text}</summary>
          <dl className="my-1 grid grid-cols-[max-content_minmax(0,1fr)] gap-x-4 rounded-md border bg-background px-3 py-1.5">
            {fields.map(([name, value]) => (
              <div key={name} className="contents">
                <dt className="text-muted-foreground">{name}</dt>
                <dd className="wrap-anywhere">{value}</dd>
              </div>
            ))}
          </dl>
        </details>
      ) : (
        <span className={cn('min-w-0 flex-1 max-sm:basis-full', look)}>{text}</span>
      )}
    </div>
  )
}

/**
 * Lines of a log, newest last. The end stays in view until somebody scrolls up to read; lines that
 * are put before the others do not move what is read. From `MANY` lines on only those on the screen
 * are drawn, and Ctrl F goes to the search of the page, which sees all of them.
 */
export function LogLines({
  lines,
  label,
  wrap = true,
  busy = false,
  before,
  onSearch,
  className
}: {
  lines: LogLine[]
  label: string
  wrap?: boolean
  busy?: boolean
  /** stands over the first line, for a button that gets earlier ones */
  before?: React.ReactNode
  /** puts the focus into the search of the page */
  onSearch?: () => void
  className?: string
}) {
  const box = useRef<HTMLDivElement>(null)
  const [now] = useState(() => new Date())
  const several = new Set(lines.map((line) => line.service)).size > 1
  const many = lines.length >= MANY
  const atEnd = useRef(true)
  const shown = useRef<{ first: LogLine | undefined; height: number }>({ first: undefined, height: 0 })

  // the long form keeps its own place (log-window.tsx)
  useLayoutEffect(() => {
    const element = box.current
    if (!element || many) return
    const { first, height } = shown.current
    if (atEnd.current) element.scrollTop = element.scrollHeight
    else if (first && first !== lines[0]) element.scrollTop += element.scrollHeight - height
    shown.current = { first: lines[0], height: element.scrollHeight }
  }, [lines, many])

  return (
    <div
      ref={box}
      role="region"
      dir="ltr"
      aria-label={label}
      aria-busy={busy}
      tabIndex={0}
      className={cn(
        'overflow-auto rounded-xl border bg-card py-2 font-mono text-xs leading-5 outline-none transition-opacity focus-visible:ring-3 focus-visible:ring-ring/50',
        busy && 'opacity-60',
        className
      )}
      onScroll={(event) => {
        const { scrollHeight, scrollTop, clientHeight } = event.currentTarget
        atEnd.current = scrollHeight - scrollTop - clientHeight < 24
      }}
      onKeyDown={(event) => {
        if (!many || !onSearch || event.key.toLowerCase() !== 'f' || !(event.ctrlKey || event.metaKey)) return
        event.preventDefault()
        onSearch()
      }}
    >
      {before}
      {many ? (
        <Window box={box} lines={lines} several={several} now={now} wrap={wrap} />
      ) : (
        <ol>
          {lines.map((line, i) => (
            <li key={`${line.at}/${line.copy_id}/${i}`}>
              <Line line={line} several={several} now={now} wrap={wrap} />
            </li>
          ))}
        </ol>
      )}
    </div>
  )
}

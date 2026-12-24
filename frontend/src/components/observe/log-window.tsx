'use client'

import { useVirtualizer } from '@tanstack/react-virtual'
import { useEffect, useLayoutEffect, useRef, type RefObject } from 'react'

import type { LogLine } from '@/lib/api/schemas'
import { Line } from './log-lines'

/** The lines on the screen and a few around them. Every line has the height it needs. */
export function LogWindow({
  box,
  lines,
  several,
  now,
  wrap
}: {
  box: RefObject<HTMLDivElement | null>
  lines: LogLine[]
  several: boolean
  now: Date
  wrap: boolean
}) {
  const atEnd = useRef(true)
  const first = useRef(lines[0])
  // eslint-disable-next-line react-hooks/incompatible-library -- nothing here is kept from one drawing to the next
  const rows = useVirtualizer({
    count: lines.length,
    getScrollElement: () => box.current,
    estimateSize: () => 20,
    overscan: 30
  })

  useEffect(() => {
    const element = box.current
    if (!element) return
    const look = () => {
      atEnd.current = element.scrollHeight - element.scrollTop - element.clientHeight < 24
    }
    element.addEventListener('scroll', look, { passive: true })
    return () => element.removeEventListener('scroll', look)
  }, [box])

  useLayoutEffect(() => {
    const before = first.current
    first.current = lines[0]
    // earlier lines came: the one that was on top stays there
    const moved = before && before !== lines[0] ? lines.indexOf(before) : -1
    if (moved > 0) rows.scrollToIndex(moved, { align: 'start' })
    else if (atEnd.current) rows.scrollToIndex(lines.length - 1, { align: 'end' })
  }, [lines, rows])

  return (
    <ol className="relative" style={{ height: rows.getTotalSize() }}>
      {rows.getVirtualItems().map((row) => (
        <li
          key={row.key}
          ref={rows.measureElement}
          data-index={row.index}
          aria-setsize={lines.length}
          aria-posinset={row.index + 1}
          className="absolute inset-x-0 top-0"
          style={{ transform: `translateY(${row.start}px)` }}
        >
          <Line line={lines[row.index]} several={several} now={now} wrap={wrap} />
        </li>
      ))}
    </ol>
  )
}

'use client'

import { useLayoutEffect, useRef } from 'react'

/**
 * Rows of a table glide to their new place when their order changes, so that the eye keeps the one it
 * was reading. The browser's own animations: a library that measures layouts is ten times the size,
 * and `<tr>` cannot be wrapped. Give each row `data-row` with its key.
 */
export function useMovedRows<E extends HTMLElement>(order: string) {
  const body = useRef<E>(null)
  const before = useRef(new Map<string, number>())
  useLayoutEffect(() => {
    const rows = [...(body.current?.querySelectorAll<HTMLElement>('[data-row]') ?? [])]
    const now = new Map(rows.map((row) => [row.dataset.row ?? '', row.offsetTop]))
    const still = matchMedia('(prefers-reduced-motion: reduce)').matches
    if (!still)
      for (const row of rows) {
        const [was, is] = [before.current.get(row.dataset.row ?? ''), now.get(row.dataset.row ?? '')]
        if (was === undefined || is === undefined || was === is) continue
        row.animate([{ transform: `translateY(${was - is}px)` }, { transform: 'none' }], { duration: 180, easing: 'ease-out' })
      }
    before.current = now
  }, [order])
  return body
}

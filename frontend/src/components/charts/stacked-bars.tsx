'use client'

import dynamic from 'next/dynamic'
import { useRef } from 'react'

import { Disclosure } from '@/components/app/disclosure'
import { sumOf, type Stack } from '@/lib/charts/stack'
import { useSeen } from '@/lib/use-seen'
import { cn } from '@/lib/utils'

const Bars = dynamic(() => import('./bars').then((file) => file.Bars), { ssr: false })

/**
 * Bars with what each of them is made of. The picture is for the eye; the names stand over it and the
 * numbers under it as a table, for everybody and for copying.
 */
export function StackedBars({
  stack,
  label,
  format,
  of,
  className
}: {
  stack: Stack
  label: string
  format: (value: number) => string
  /** what a bar is, over the first column of the table */
  of: string
  className?: string
}) {
  const box = useRef<HTMLDivElement>(null)
  const near = useSeen(box, '300px')
  const { bars, groups } = stack
  return (
    <figure aria-label={label} className="flex flex-col gap-3 rounded-xl border bg-card p-4">
      {groups.length > 1 ? (
        <ul className="flex flex-wrap gap-x-5 gap-y-1.5 text-xs">
          {groups.map(({ id, name, color }) => (
            <li key={id} className="flex items-center gap-1.5">
              <span aria-hidden className="size-2.5 rounded-xs" style={{ background: color }} />
              <bdi>{name}</bdi>
            </li>
          ))}
        </ul>
      ) : null}
      <div ref={box} dir="ltr" aria-hidden className={cn('mt-auto h-56', className)}>
        {near ? <Bars stack={stack} format={format} /> : null}
      </div>
      <Disclosure title="The numbers">
        <div className="relative overflow-x-auto" tabIndex={0} role="group" aria-label={`${label}, as a table`}>
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b text-xs text-muted-foreground">
                <th scope="col" className="py-1.5 pe-4 text-start font-medium">
                  {of}
                </th>
                {groups.map(({ id, name }) => (
                  <th key={id} scope="col" className="px-3 py-1.5 text-end font-medium">
                    <bdi>{name}</bdi>
                  </th>
                ))}
                {groups.length > 1 ? (
                  <th scope="col" className="py-1.5 ps-3 text-end font-medium">
                    Together
                  </th>
                ) : null}
              </tr>
            </thead>
            <tbody className="divide-y">
              {bars.map((bar) => (
                <tr key={bar.id}>
                  <th scope="row" className="py-1.5 pe-4 text-start font-normal whitespace-nowrap">
                    {bar.full ?? bar.label}
                  </th>
                  {groups.map(({ id }) => (
                    <td key={id} className="px-3 py-1.5 text-end tabular-nums">
                      {bar.parts[id] ? format(bar.parts[id]) : '—'}
                    </td>
                  ))}
                  {groups.length > 1 ? (
                    <td className="py-1.5 ps-3 text-end font-medium tabular-nums">{format(sumOf(bar))}</td>
                  ) : null}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Disclosure>
    </figure>
  )
}

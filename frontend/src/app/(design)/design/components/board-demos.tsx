'use client'

import { useMemo, useState } from 'react'

import { Section } from '@/components/app/section'
import { LiveDrawing } from '@/components/architecture/live-drawing'
import { PartDetails } from '@/components/architecture/part-details'
import { PartLook } from '@/components/architecture/part-look'
import { PartsBoard } from '@/components/architecture/parts-board'
import { shapesOf } from '@/components/architecture/shape'
import { Rolling } from '@/components/app/rolling'
import { StackedBars } from '@/components/charts/stacked-bars'
import { Button } from '@/components/ui/button'
import { formatMoney } from '@/lib/billing'
import { stackOf } from '@/lib/charts/stack'
import { design, made } from '../_data/design'

/** The one drawing of the product: a design, and the same design while it is made. */
export function Boards() {
  const [at, setAt] = useState(2)
  const shapes = useMemo(() => shapesOf(design), [])
  const names = ['Approved', 'AWS works', 'Containers start', 'It runs', 'It failed']
  return (
    <Section id="board" title="The board" aside="Click or Enter opens a part; Ctrl and the wheel make it larger">
      <div className="space-y-6">
        <PartsBoard
          {...shapes}
          look={PartLook}
          label="Drawing of a design"
          details={(component) => <PartDetails component={component} plan={design} />}
        />
        <div className="space-y-3">
          <div className="flex flex-wrap gap-2" role="group" aria-label="How far the deployment is">
            {names.map((name, i) => (
              <Button
                key={name}
                size="sm"
                variant={i === at ? 'default' : 'outline'}
                aria-pressed={i === at}
                onClick={() => setAt(i)}
              >
                {name}
              </Button>
            ))}
          </div>
          <LiveDrawing deployment={made(at)} plan={design} />
        </div>
      </div>
    </Section>
  )
}

/** A number under the hand of a person. Never the price of a plan that waits for a decision. */
export function RollingNumbers() {
  const [copies, setCopies] = useState(2)
  return (
    <Section id="rolling" title="Numbers that a person changes">
      <div className="flex flex-wrap items-center gap-4 rounded-xl border p-4">
        <Button variant="outline" size="sm" onClick={() => setCopies((n) => Math.max(1, n - 1))}>
          One copy less
        </Button>
        <Button variant="outline" size="sm" onClick={() => setCopies((n) => n + 1)}>
          One copy more
        </Button>
        <p className="text-sm">
          {copies} {copies === 1 ? 'copy' : 'copies'},{' '}
          <span className="text-lg font-semibold">
            <Rolling value={copies * 9.01 + 24.4} format={{ style: 'currency', currency: 'USD' }} />
          </span>{' '}
          a month
        </p>
      </div>
    </Section>
  )
}

const MONTHS = ['Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
const PROJECTS: [string, number[]][] = [
  ['Bookshop', [48, 48, 61, 61, 74, 52]],
  ['Clinic', [0, 0, 22, 45, 45, 31]],
  ['Delivery', [0, 0, 0, 96, 210, 148]],
  ['Library', [12, 12, 12, 12, 12, 8]],
  ['Museum', [0, 7, 7, 7, 7, 5]],
  ['Tickets', [3, 3, 3, 3, 3, 2]]
]
const names = MONTHS.map((label, i) => ({ id: String(i), label }))
const amounts = PROJECTS.flatMap(([name, values]) =>
  values.flatMap((value, i) => (value ? [{ bar: String(i), id: name, name, value }] : []))
)

/** Money and use over time. A stack has at most four parts with a colour; the others are one part. */
export function Charts() {
  return (
    <Section id="charts" title="Bars" aside="The numbers stand under each picture">
      <div className="grid gap-4 xl:grid-cols-2">
        <StackedBars
          label="Costs of six projects"
          of="Month"
          format={(usd) => formatMoney(usd)}
          stack={stackOf(names, amounts, 'Other projects')}
        />
        <StackedBars
          label="Costs of one project"
          of="Month"
          format={(usd) => formatMoney(usd)}
          stack={stackOf(
            names,
            amounts.filter(({ id }) => id === 'Bookshop'),
            'Other projects'
          )}
        />
      </div>
    </Section>
  )
}

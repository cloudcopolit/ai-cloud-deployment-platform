'use client'

import { useMemo, useState } from 'react'

import { Section } from '@/components/app/section'
import { LiveDrawing } from '@/components/architecture/live-drawing'
import { PartDetails } from '@/components/architecture/part-details'
import { PartLook } from '@/components/architecture/part-look'
import { PartsBoard } from '@/components/architecture/parts-board'
import { shapesOf } from '@/components/architecture/shape'
import { Rolling } from '@/components/app/rolling'
import { Button } from '@/components/ui/button'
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

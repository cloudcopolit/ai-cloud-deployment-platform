'use client'

import { DataTable } from '@/components/app/data-table'
import { Disclosure } from '@/components/app/disclosure'
import { Section } from '@/components/app/section'
import { Notice } from '@/components/app/states'
import type { DesignReasons, Requirement } from '@/lib/api/schemas'
import { Comparison } from './comparison'

const ORIGIN: Record<Requirement['source'], string> = {
  code: 'Your code',
  answer: 'You answered',
  workload: 'You said',
  rule: 'Our rule',
  default: 'Assumed'
}

/** What the design has to do, where that comes from, and which part does it. */
export function DesignReasonsSection({ reasons }: { reasons: DesignReasons }) {
  const open = reasons.requirements.filter((requirement) => requirement.met_by.length === 0)
  const met = reasons.requirements.filter((requirement) => requirement.met_by.length > 0)
  return (
    <>
      <Section id="requirements" title="What it has to do">
        <p className="max-w-prose text-sm text-muted-foreground">
          Every requirement says where it comes from, and every part of the design answers at least one.
        </p>
        {open.length ? (
          <Notice tone="warning" title="Nothing in this design answers">
            <ul className="space-y-1">
              {open.map((requirement) => (
                <li key={requirement.id}>
                  <span className="text-foreground">{requirement.statement}</span> {requirement.note}
                </li>
              ))}
            </ul>
          </Notice>
        ) : null}
        {reasons.unasked.length ? (
          <Notice tone="warning" title={`Nothing asks for ${reasons.unasked.join(', ')}`}>
            Somebody added it by hand. It costs money and answers no requirement we know of.
          </Notice>
        ) : null}
        <DataTable
          caption="Requirements"
          rows={met}
          rowKey={(requirement) => requirement.id}
          empty={null}
          columns={[
            {
              id: 'what',
              header: 'Requirement',
              lead: true,
              cell: (r) => <span className="block max-w-prose font-medium">{r.statement}</span>
            },
            {
              id: 'from',
              header: 'Where it comes from',
              cell: (r) => (
                <>
                  {ORIGIN[r.source]}
                  {r.where.map((place) => (
                    <code key={place} className="block font-mono text-xs break-all text-muted-foreground">
                      {place}
                    </code>
                  ))}
                </>
              )
            },
            {
              id: 'by',
              header: 'Answered by',
              cell: (r) => <span className="font-mono text-xs break-words">{r.met_by.join(', ')}</span>
            }
          ]}
        />
      </Section>

      {reasons.options.length ? (
        <Section id="ways" title="Ways to run it">
          <p className="max-w-prose text-sm text-muted-foreground">
            What CloudPilot can deploy today, scored by fixed rules. You choose the place and the size for each environment, so
            testing can be small and production safe. Prices as of {reasons.pricing_as_of}.
          </p>
          <Comparison reasons={reasons} />
          <Disclosure title="What we left out, and why">
            <dl className="space-y-2 pt-2 text-sm">
              {reasons.left_out.map((other) => (
                <div key={other.name} className="grid gap-x-3 sm:grid-cols-[14rem_1fr]">
                  <dt className="font-medium">{other.name}</dt>
                  <dd className="text-muted-foreground">{other.reason}</dd>
                </div>
              ))}
            </dl>
          </Disclosure>
        </Section>
      ) : null}
    </>
  )
}
